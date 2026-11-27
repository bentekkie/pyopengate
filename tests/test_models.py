"""Unit tests for pyopengate data models."""

from __future__ import annotations

from datetime import UTC, datetime

from pyopengate.models import (
    OpenGateAddress,
    OpenGateGate,
    clean_sip_phone,
    parse_call_history,
    parse_coordinates,
    parse_datetime,
)


def test_parse_datetime_variants() -> None:
    """Test ISO-8601, epoch seconds, epoch ms, and invalid values."""
    dt_iso = parse_datetime("2026-11-27T10:15:30Z")
    assert dt_iso == datetime(2026, 11, 27, 10, 15, 30, tzinfo=UTC)

    dt_sec = parse_datetime(1700000000)
    assert dt_sec == datetime.fromtimestamp(1700000000, tz=UTC)

    dt_ms = parse_datetime(1700000000000)
    assert dt_ms == datetime.fromtimestamp(1700000000, tz=UTC)

    assert parse_datetime("") is None
    assert parse_datetime(None) is None
    assert parse_datetime("not-a-date") is None


def test_parse_coordinates_geojson_order() -> None:
    """Verify GeoJSON [lng, lat] converts to (lat, lng)."""
    lat, lng = parse_coordinates({"gateLoc": {"coordinates": [34.632127, 31.767201]}})
    assert lat == 31.767201
    assert lng == 34.632127

    assert parse_coordinates({}) == (None, None)
    assert parse_coordinates({"gateLoc": {"coordinates": [1]}}) == (None, None)


def test_clean_sip_phone() -> None:
    """Verify OpenGate 'false' sentinel maps to None."""
    assert clean_sip_phone("false") is None
    assert clean_sip_phone("FALSE") is None
    assert clean_sip_phone("") is None
    assert clean_sip_phone(None) is None
    assert clean_sip_phone("0721234567") == "0721234567"


def test_parse_call_history_sorts_newest_first() -> None:
    """Verify call history records are parsed and sorted newest-first."""
    records = parse_call_history(
        [
            {
                "_id": "old",
                "userPhone": "0501111111",
                "gatePhone": "0529999999",
                "nickname": "Alice",
                "speed": 3,
                "createdDate": "2026-11-26T08:00:00Z",
            },
            {
                "_id": "new",
                "userPhone": "0502222222",
                "gatePhone": "0529999999",
                "nickname": "",
                "speed": 0,
                "createdDate": "2026-11-27T09:30:00Z",
            },
        ]
    )
    assert [r.call_id for r in records] == ["new", "old"]
    assert records[0].nickname is None
    assert records[1].nickname == "Alice"


def test_address_and_gate_from_dict() -> None:
    """Verify address and gate normalization."""
    addr = OpenGateAddress.from_dict(
        {
            "_id": "addr1",
            "address": "123 Herzl St, Ashdod",
            "subscription": ["parking"],
            "leftDays": 120,
            "managers": ["user1"],
            "isCallDistanceAllowed": True,
            "isRenew": True,
        },
        user_id="user1",
    )
    assert addr.address_id == "addr1"
    assert addr.subscription_type == "parking"
    assert addr.subscription_label == "Annual Parking"
    assert addr.is_manager is True
    assert addr.left_days == 120

    gate = OpenGateGate.from_dict(
        {
            "_id": "gate1",
            "name": "",
            "phone": "0521234567",
            "sipPhone": "false",
            "callDistance": 300,
            "gateLoc": {"coordinates": [34.63, 31.76]},
        },
        address_id=addr.address_id,
        address_name=addr.address,
        is_call_distance_allowed=addr.is_call_distance_allowed,
        is_manager=addr.is_manager,
    )
    assert gate.name == "0521234567"  # falls back to phone
    assert gate.sip_phone is None
    assert gate.latitude == 31.76
    assert gate.longitude == 34.63
