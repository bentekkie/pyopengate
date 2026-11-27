"""Typed data models for pyopengate."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .const import SUBSCRIPTION_LABELS


def parse_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 string or epoch timestamp into a UTC datetime."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        ts = value / 1000.0 if value > 1e12 else float(value)
        return datetime.fromtimestamp(ts, tz=UTC)
    if isinstance(value, str):
        raw = value.strip()
        if raw.endswith("Z"):
            raw = f"{raw[:-1]}+00:00"
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return None
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def parse_coordinates(raw_gate: dict[str, Any]) -> tuple[float | None, float | None]:
    """Extract (latitude, longitude) from GeoJSON gateLoc."""
    gate_loc = raw_gate.get("gateLoc")
    if isinstance(gate_loc, dict):
        coords = gate_loc.get("coordinates")
        if isinstance(coords, (list, tuple)) and len(coords) >= 2:
            try:
                # GeoJSON order is [longitude, latitude]
                lng = float(coords[0])
                lat = float(coords[1])
                return lat, lng
            except (TypeError, ValueError):
                pass
    return None, None


def clean_sip_phone(value: Any) -> str | None:
    """Normalize sipPhone where OpenGate uses 'false' or '' to indicate none."""
    if not value or str(value).lower() == "false":
        return None
    return str(value)


@dataclass(slots=True)
class OpenGateCallRecord:
    """Normalized call history entry for a gate."""

    call_id: str
    user_phone: str | None
    gate_phone: str | None
    nickname: str | None
    speed: int | float | None
    created_at: datetime | None
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> OpenGateCallRecord:
        """Create an OpenGateCallRecord from an API dictionary."""
        return cls(
            call_id=str(item.get("_id", "")),
            user_phone=item.get("userPhone"),
            gate_phone=item.get("gatePhone"),
            nickname=item.get("nickname") or None,
            speed=item.get("speed"),
            created_at=parse_datetime(item.get("createdDate")),
            raw=item,
        )


def parse_call_history(items: list[dict[str, Any]]) -> list[OpenGateCallRecord]:
    """Parse call history items sorted newest-first."""
    records = [OpenGateCallRecord.from_dict(item) for item in items if isinstance(item, dict)]
    records.sort(
        key=lambda rec: rec.created_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )
    return records


@dataclass(slots=True)
class OpenGateGate:
    """Normalized OpenGate gate model."""

    gate_id: str
    address_id: str
    address_name: str
    name: str
    phone: str
    sip_phone: str | None
    call_distance: int | None
    latitude: float | None
    longitude: float | None
    is_call_distance_allowed: bool
    is_manager: bool
    call_history: list[OpenGateCallRecord] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(
        cls,
        raw_gate: dict[str, Any],
        *,
        address_id: str,
        address_name: str,
        is_call_distance_allowed: bool = False,
        is_manager: bool = False,
        call_history: list[OpenGateCallRecord] | None = None,
    ) -> OpenGateGate:
        """Create an OpenGateGate from an API dictionary."""
        gate_id = str(raw_gate.get("_id", ""))
        phone = str(raw_gate.get("phone") or "")
        name = str(raw_gate.get("name") or phone or f"Gate {gate_id[:6]}")
        lat, lng = parse_coordinates(raw_gate)
        return cls(
            gate_id=gate_id,
            address_id=address_id,
            address_name=address_name,
            name=name,
            phone=phone,
            sip_phone=clean_sip_phone(raw_gate.get("sipPhone")),
            call_distance=raw_gate.get("callDistance"),
            latitude=lat,
            longitude=lng,
            is_call_distance_allowed=is_call_distance_allowed,
            is_manager=is_manager,
            call_history=call_history or [],
            raw=raw_gate,
        )


@dataclass(slots=True)
class OpenGateAddress:
    """Normalized OpenGate address model."""

    address_id: str
    address: str
    subscription_type: str
    subscription_label: str
    left_days: int | float | None
    is_manager: bool
    is_call_distance_allowed: bool
    is_just_call: bool
    is_renew: bool
    asked_to_stop_subscription: bool
    gates: list[OpenGateGate] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(
        cls,
        raw_addr: dict[str, Any],
        *,
        user_id: str = "",
        gates: list[OpenGateGate] | None = None,
    ) -> OpenGateAddress:
        """Create an OpenGateAddress from an API dictionary."""
        addr_id = str(raw_addr.get("_id", ""))
        sub_list = raw_addr.get("subscription")
        sub_type = ""
        if isinstance(sub_list, list) and sub_list:
            sub_type = str(sub_list[0])
        elif isinstance(sub_list, str):
            sub_type = sub_list

        managers = raw_addr.get("managers") or []
        is_manager = bool(user_id and user_id in managers)
        left_days_raw = raw_addr.get("leftDays")
        left_days = left_days_raw if isinstance(left_days_raw, (int, float)) else None

        return cls(
            address_id=addr_id,
            address=str(raw_addr.get("address") or f"Address {addr_id[:6]}"),
            subscription_type=sub_type,
            subscription_label=SUBSCRIPTION_LABELS.get(sub_type, sub_type or "Unknown"),
            left_days=left_days,
            is_manager=is_manager,
            is_call_distance_allowed=bool(raw_addr.get("isCallDistanceAllowed", False)),
            is_just_call=bool(raw_addr.get("isJustCall", False)),
            is_renew=bool(raw_addr.get("isRenew", False)),
            asked_to_stop_subscription=bool(raw_addr.get("askedToStopSubscription", False)),
            gates=gates or [],
            raw=raw_addr,
        )


@dataclass(slots=True)
class OpenGateAccountSnapshot:
    """Full snapshot of an OpenGate account's profile, addresses, and gates."""

    user_info: dict[str, Any]
    addresses: dict[str, OpenGateAddress]
    gates: dict[str, OpenGateGate]
