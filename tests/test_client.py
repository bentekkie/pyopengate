"""Unit tests for pyopengate.OpenGateClient."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from pyopengate import (
    OpenGateAuthError,
    OpenGateCallError,
    OpenGateClient,
    OpenGateConnectionError,
)


class FakeResponse:
    """Minimal async context-manager mock for aiohttp.ClientResponse."""

    def __init__(self, body: Any, status: int = 200) -> None:
        self.status = status
        if isinstance(body, str):
            self._text = body
        else:
            self._text = json.dumps(body)

    async def text(self) -> str:
        return self._text

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


class FakeSession:
    """Mock aiohttp.ClientSession recording requests and returning queued responses."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.requests: list[tuple[str, str, dict[str, Any]]] = []
        self.closed = False

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append(("GET", url, kwargs))
        return self._handler("GET", url, kwargs)

    def post(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append(("POST", url, kwargs))
        return self._handler("POST", url, kwargs)

    def put(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append(("PUT", url, kwargs))
        return self._handler("PUT", url, kwargs)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_sms_auth_flow() -> None:
    """Verify SMS code generation and OTP verification store uqid."""

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> FakeResponse:
        if url.endswith("/sms/generateSmsCode"):
            assert kwargs["json"] == {"ext": "972", "phone": "0501234567"}
            return FakeResponse(True)
        if url.endswith("/sms/verifySmsCode"):
            assert kwargs["json"]["smsCode"] == "4321"
            assert "uqid" not in kwargs["json"]
            return FakeResponse({"_id": "u1", "uqid": "tok_abc", "phone": "0501234567"})
        raise AssertionError(f"Unexpected call {method} {url}")

    session = FakeSession(handler)
    client = OpenGateClient(session=session)
    # Disable sleep delay during test
    client._last_post_time = 0.0

    await client.async_generate_sms_code("+972", "0501234567")
    # Reset throttle timer to keep test instant
    client._last_post_time = 0.0
    profile = await client.async_verify_sms_code("972", "0501234567", "4321")

    assert profile["uqid"] == "tok_abc"
    assert client.uqid == "tok_abc"


@pytest.mark.asyncio
async def test_denied_raises_auth_error() -> None:
    """Verify plain-text 'denied' raises OpenGateAuthError."""
    session = FakeSession(lambda m, u, kw: FakeResponse("denied", status=200))
    client = OpenGateClient(session=session, uqid="bad_token")

    with pytest.raises(OpenGateAuthError):
        await client.async_is_logged()


@pytest.mark.asyncio
async def test_http_500_raises_connection_error() -> None:
    """Verify HTTP 500 raises OpenGateConnectionError."""
    session = FakeSession(lambda m, u, kw: FakeResponse("server error", status=500))
    client = OpenGateClient(session=session, uqid="tok")

    with pytest.raises(OpenGateConnectionError):
        await client.async_get_addresses_raw()


@pytest.mark.asyncio
async def test_fetch_snapshot_with_history_and_parkinglot_filtering() -> None:
    """Verify snapshot parses addresses, gates, manager call history, and hides parkinglot."""

    def handler(method: str, url: str, kwargs: dict[str, Any]) -> FakeResponse:
        assert kwargs["params"]["uqid"] == "tok_1"
        if url.endswith("/customers/isLogged"):
            return FakeResponse({"_id": "u1", "uqid": "tok_1", "isAdmin": False})
        if url.endswith("/addresses"):
            return FakeResponse(
                [
                    {
                        "_id": "a1",
                        "address": "Home Building",
                        "subscription": ["building"],
                        "leftDays": 90,
                        "managers": ["u1"],
                        "isCallDistanceAllowed": False,
                        "gates": [
                            {
                                "_id": "g1",
                                "name": "Main Gate",
                                "phone": "0521112222",
                                "sipPhone": "false",
                                "callDistance": 500,
                                "gateLoc": {"coordinates": [34.63, 31.76]},
                            }
                        ],
                    },
                    {
                        "_id": "a2",
                        "address": "Public Lot",
                        "subscription": ["parkinglot"],
                        "leftDays": 10,
                        "managers": [],
                        "gates": [{"_id": "g_hidden", "phone": "0523334444"}],
                    },
                ]
            )
        if "/gates/callHistory/0521112222" in url:
            assert kwargs["params"]["addressId"] == "a1"
            return FakeResponse(
                [
                    {
                        "_id": "c1",
                        "userPhone": "0509999999",
                        "gatePhone": "0521112222",
                        "nickname": "Ben",
                        "speed": 3,
                        "createdDate": "2026-11-27T12:00:00Z",
                    }
                ]
            )
        raise AssertionError(f"Unexpected call {method} {url}")

    client = OpenGateClient(session=FakeSession(handler), uqid="tok_1")
    snap = await client.async_fetch_snapshot(poll_call_history=True)

    assert "a1" in snap.addresses
    assert "g1" in snap.gates
    assert "g_hidden" not in snap.gates
    assert len(snap.gates["g1"].call_history) == 1
    assert snap.gates["g1"].call_history[0].nickname == "Ben"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error_code",
    [
        "trialEnd",
        "blocked",
        "gateNotClooseToAddress",
        "clocksModeIsActive_protectGate",
        "limitedCallDistance",
    ],
)
async def test_call_gate_rejections(error_code: str) -> None:
    """Verify known callNow rejection strings raise OpenGateCallError."""
    session = FakeSession(lambda m, u, kw: FakeResponse(json.dumps(error_code)))
    client = OpenGateClient(session=session, uqid="tok_1")

    with pytest.raises(OpenGateCallError) as exc_info:
        await client.async_call_gate("g1")
    assert exc_info.value.code == error_code


@pytest.mark.asyncio
async def test_call_gate_with_location() -> None:
    """Verify callNow sends compact userLocation JSON when supplied."""
    session = FakeSession(lambda m, u, kw: FakeResponse({"status": "ok"}))
    client = OpenGateClient(session=session, uqid="tok_1")

    result = await client.async_call_gate(
        "g1",
        call_type="manualCall",
        user_location={"latitude": 31.76, "longitude": 34.63},
    )
    assert result == {"status": "ok"}
    _, _, kwargs = session.requests[0]
    assert kwargs["params"]["gateId"] == "g1"
    assert kwargs["params"]["type"] == "manualCall"
    assert json.loads(kwargs["params"]["userLocation"]) == {
        "latitude": 31.76,
        "longitude": 34.63,
    }


@pytest.mark.asyncio
async def test_open_parking_lot_errors_and_success() -> None:
    """Verify parking lot opening injects uqid and raises on rejection statuses."""
    responses = iter(
        [
            FakeResponse({"status": "opening"}),
            FakeResponse({"status": "notFrontOfParkinglot"}),
        ]
    )
    session = FakeSession(lambda m, u, kw: next(responses))
    client = OpenGateClient(session=session, uqid="tok_1")

    res = await client.async_open_parking_lot(31.76, 34.63)
    assert res == {"status": "opening"}
    assert session.requests[0][2]["json"]["uqid"] == "tok_1"

    client._last_post_time = 0.0
    with pytest.raises(OpenGateCallError) as exc_info:
        await client.async_open_parking_lot(31.76, 34.63)
    assert exc_info.value.code == "notFrontOfParkinglot"


@pytest.mark.asyncio
async def test_post_throttling(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify consecutive POST calls honor the 1 req/sec client throttle."""
    slept: list[float] = []

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    session = FakeSession(lambda m, u, kw: FakeResponse({"ok": True}))
    client = OpenGateClient(session=session, uqid="tok_1")

    await client.async_open_parking_lot(31.76, 34.63)
    await client.async_open_parking_lot(31.76, 34.63)

    assert len(slept) == 1
    assert 0 < slept[0] <= 1.0
