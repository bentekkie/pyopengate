"""Async HTTP client for OpenGate (https://api.opengate.io)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from types import TracebackType
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    API_BASE_URL,
    CALL_ERROR_MESSAGES,
    DEFAULT_DEVICE_TYPE,
    DEFAULT_DEVICE_VERSION,
    DEFAULT_PLATFORM,
    DEFAULT_TIMEOUT_SECONDS,
    PARKING_LOT_ERROR_MESSAGES,
    POST_MIN_INTERVAL_SECONDS,
)
from .exceptions import (
    OpenGateAuthError,
    OpenGateCallError,
    OpenGateConnectionError,
)
from .models import (
    OpenGateAccountSnapshot,
    OpenGateAddress,
    OpenGateCallRecord,
    OpenGateGate,
    parse_call_history,
)

_LOGGER = logging.getLogger(__name__)


class OpenGateClient:
    """Async client for the OpenGate REST API."""

    def __init__(
        self,
        session: aiohttp.ClientSession | None = None,
        uqid: str | None = None,
        *,
        base_url: str = API_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """Initialize the client.

        If ``session`` is omitted, a dedicated ``aiohttp.ClientSession`` is created
        lazily and closed when using ``async with OpenGateClient(...)`` or calling
        ``await client.async_close()``.
        """
        self._session = session
        self._owns_session = session is None
        self._uqid = uqid
        self._base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._post_lock = asyncio.Lock()
        self._last_post_time: float = 0.0

    async def __aenter__(self) -> OpenGateClient:
        """Enter async context manager."""
        self._ensure_session()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit async context manager and close owned session."""
        await self.async_close()

    def _ensure_session(self) -> aiohttp.ClientSession:
        """Return active ClientSession, creating one if this client owns it."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self._session

    async def async_close(self) -> None:
        """Close the underlying aiohttp session if owned by this client."""
        if self._owns_session and self._session is not None and not self._session.closed:
            await self._session.close()

    @property
    def uqid(self) -> str | None:
        """Return the current uqid authentication token."""
        return self._uqid

    def set_uqid(self, uqid: str) -> None:
        """Update the uqid authentication token."""
        self._uqid = uqid

    async def _throttle_post(self) -> None:
        """Enforce the 1 req/sec client-side throttle on POST requests."""
        async with self._post_lock:
            now = time.monotonic()
            elapsed = now - self._last_post_time
            if self._last_post_time > 0 and elapsed < POST_MIN_INTERVAL_SECONDS:
                await asyncio.sleep(POST_MIN_INTERVAL_SECONDS - elapsed)
            self._last_post_time = time.monotonic()

    async def _parse_response(self, response: aiohttp.ClientResponse) -> Any:
        """Parse an OpenGate API response and raise typed errors."""
        if response.status in (401, 403):
            raise OpenGateAuthError(f"Authentication failed (HTTP {response.status})")

        text = await response.text()
        if response.status >= 400:
            raise OpenGateConnectionError(
                f"OpenGate API returned HTTP {response.status}: {text[:200]}"
            )

        stripped = text.strip()
        if stripped in ("denied", '"denied"'):
            raise OpenGateAuthError("OpenGate API returned 'denied'; token may be expired")

        if not stripped:
            return None

        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            return stripped

        if data == "denied":
            raise OpenGateAuthError("OpenGate API returned 'denied'; token may be expired")

        return data

    async def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        authenticated: bool = True,
    ) -> Any:
        """Perform a GET request against the OpenGate API."""
        query_params: dict[str, str] = {}
        if authenticated:
            if not self._uqid:
                raise OpenGateAuthError("No uqid token configured")
            query_params["uqid"] = self._uqid
        if params:
            for key, value in params.items():
                if value is not None:
                    query_params[key] = str(value)

        url = f"{self._base_url}{path}"
        headers = {"Accept": "application/json"}
        session = self._ensure_session()

        try:
            async with session.get(
                url,
                params=query_params,
                headers=headers,
                timeout=self._timeout,
            ) as response:
                return await self._parse_response(response)
        except (OpenGateAuthError, OpenGateConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise OpenGateConnectionError(f"Error communicating with OpenGate: {err}") from err

    async def _post(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        authenticated: bool = True,
    ) -> Any:
        """Perform a POST request with JSON body and 1 req/sec client throttle."""
        await self._throttle_post()
        payload = dict(body or {})
        if authenticated:
            if not self._uqid:
                raise OpenGateAuthError("No uqid token configured")
            payload["uqid"] = self._uqid

        url = f"{self._base_url}{path}"
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }
        session = self._ensure_session()

        try:
            async with session.post(
                url,
                json=payload,
                headers=headers,
                timeout=self._timeout,
            ) as response:
                return await self._parse_response(response)
        except (OpenGateAuthError, OpenGateConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise OpenGateConnectionError(f"Error communicating with OpenGate: {err}") from err

    async def _put(
        self,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        authenticated: bool = True,
    ) -> Any:
        """Perform a PUT request with JSON body."""
        payload = dict(body or {})
        if authenticated:
            if not self._uqid:
                raise OpenGateAuthError("No uqid token configured")
            payload["uqid"] = self._uqid

        url = f"{self._base_url}{path}"
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }
        session = self._ensure_session()

        try:
            async with session.put(
                url,
                json=payload,
                headers=headers,
                timeout=self._timeout,
            ) as response:
                return await self._parse_response(response)
        except (OpenGateAuthError, OpenGateConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise OpenGateConnectionError(f"Error communicating with OpenGate: {err}") from err

    # ------------------------------------------------------------------
    # Authentication (SMS OTP & session validation)
    # ------------------------------------------------------------------

    async def async_generate_sms_code(self, ext: str, phone: str) -> Any:
        """Request an SMS OTP code for the given country code and phone number."""
        clean_ext = ext.lstrip("+").strip()
        clean_phone = phone.strip()
        result = await self._post(
            "/sms/generateSmsCode",
            {"ext": clean_ext, "phone": clean_phone},
            authenticated=False,
        )
        if not result:
            raise OpenGateConnectionError("Failed to request SMS verification code")
        return result

    async def async_verify_sms_code(
        self,
        ext: str,
        phone: str,
        sms_code: str,
        *,
        platform: str = DEFAULT_PLATFORM,
        device_version: str = DEFAULT_DEVICE_VERSION,
        device_type: str = DEFAULT_DEVICE_TYPE,
    ) -> dict[str, Any]:
        """Verify an SMS OTP code and return the user profile including uqid."""
        clean_ext = ext.lstrip("+").strip()
        clean_phone = phone.strip()
        result = await self._post(
            "/sms/verifySmsCode",
            {
                "ext": clean_ext,
                "phone": clean_phone,
                "smsCode": sms_code.strip(),
                "platform": platform,
                "deviceVersion": device_version,
                "deviceType": device_type,
            },
            authenticated=False,
        )
        if not isinstance(result, dict) or not result.get("uqid"):
            raise OpenGateAuthError("Invalid SMS verification code")
        self._uqid = str(result["uqid"])
        return result

    async def async_is_logged(self) -> dict[str, Any]:
        """Validate the current uqid and return the user profile."""
        result = await self._get("/customers/isLogged")
        if not isinstance(result, dict) or not (result.get("uqid") or result.get("_id")):
            raise OpenGateAuthError("Invalid or expired OpenGate session")
        return result

    # ------------------------------------------------------------------
    # Discovery & polling
    # ------------------------------------------------------------------

    async def async_get_addresses_raw(self) -> list[dict[str, Any]]:
        """Return the raw list of addresses and nested gates from GET /addresses."""
        result = await self._get("/addresses")
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        raise OpenGateConnectionError(
            f"Unexpected /addresses payload type: {type(result).__name__}"
        )

    async def async_get_gates_raw(self) -> list[dict[str, Any]]:
        """Return the raw flat list of gates from GET /gates."""
        result = await self._get("/gates")
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []

    async def async_reset_addresses_cache(self) -> Any:
        """Ask the OpenGate backend to reset its cached address list."""
        return await self._get("/addresses/resetCache")

    async def async_get_call_history_raw(
        self,
        gate_phone: str,
        address_id: str,
    ) -> list[dict[str, Any]]:
        """Fetch raw call history entries for a gate (requires address manager role)."""
        encoded_phone = quote(gate_phone, safe="")
        result = await self._get(
            f"/gates/callHistory/{encoded_phone}",
            {"addressId": address_id},
        )
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []

    async def async_get_call_history(
        self,
        gate_phone: str,
        address_id: str,
    ) -> list[OpenGateCallRecord]:
        """Fetch parsed call history entries sorted newest-first."""
        raw = await self.async_get_call_history_raw(gate_phone, address_id)
        return parse_call_history(raw)

    async def async_fetch_snapshot(
        self,
        *,
        poll_call_history: bool = True,
    ) -> OpenGateAccountSnapshot:
        """Fetch user profile, addresses, gates, and optional manager call history."""
        user_info = await self.async_is_logged()
        raw_addresses = await self.async_get_addresses_raw()

        user_id = str(user_info.get("_id", ""))
        is_admin = bool(user_info.get("isAdmin", False))

        addresses: dict[str, OpenGateAddress] = {}
        gates: dict[str, OpenGateGate] = {}

        for raw_addr in raw_addresses:
            addr_id = str(raw_addr.get("_id", ""))
            if not addr_id:
                continue

            addr = OpenGateAddress.from_dict(raw_addr, user_id=user_id)
            raw_gates = raw_addr.get("gates") or []

            # Mirror mobile app behavior: hide parkinglot gates for non-admins
            if addr.subscription_type != "parkinglot" or is_admin:
                for raw_gate in raw_gates:
                    if not isinstance(raw_gate, dict):
                        continue
                    gate_id = str(raw_gate.get("_id", ""))
                    if not gate_id:
                        continue
                    phone = str(raw_gate.get("phone") or "")

                    call_history: list[OpenGateCallRecord] = []
                    if poll_call_history and addr.is_manager and phone:
                        try:
                            call_history = await self.async_get_call_history(phone, addr_id)
                        except OpenGateAuthError:
                            raise
                        except OpenGateConnectionError as err:
                            _LOGGER.debug(
                                "Failed to fetch call history for gate %s: %s",
                                gate_id,
                                err,
                            )

                    gate = OpenGateGate.from_dict(
                        raw_gate,
                        address_id=addr_id,
                        address_name=addr.address,
                        is_call_distance_allowed=addr.is_call_distance_allowed,
                        is_manager=addr.is_manager,
                        call_history=call_history,
                    )
                    addr.gates.append(gate)
                    gates[gate_id] = gate

            addresses[addr_id] = addr

        # Fallback: query /gates if /addresses yielded no gates
        if not gates:
            try:
                standalone_gates = await self.async_get_gates_raw()
            except OpenGateAuthError:
                raise
            except OpenGateConnectionError as err:
                _LOGGER.debug("Fallback /gates call failed: %s", err)
                standalone_gates = []

            if standalone_gates:
                fallback_addr_id = f"account_{user_id or 'default'}"
                fallback_gates: list[OpenGateGate] = []
                for raw_gate in standalone_gates:
                    gate_id = str(raw_gate.get("_id", ""))
                    if not gate_id or gate_id in gates:
                        continue
                    gate = OpenGateGate.from_dict(
                        raw_gate,
                        address_id=fallback_addr_id,
                        address_name="OpenGate Account",
                    )
                    fallback_gates.append(gate)
                    gates[gate_id] = gate

                if fallback_gates:
                    addresses[fallback_addr_id] = OpenGateAddress(
                        address_id=fallback_addr_id,
                        address="OpenGate Account",
                        subscription_type="unknown",
                        subscription_label="Unknown",
                        left_days=None,
                        is_manager=False,
                        is_call_distance_allowed=False,
                        is_just_call=False,
                        is_renew=False,
                        asked_to_stop_subscription=False,
                        gates=fallback_gates,
                        raw={},
                    )

        return OpenGateAccountSnapshot(
            user_info=user_info,
            addresses=addresses,
            gates=gates,
        )

    # ------------------------------------------------------------------
    # Gate & parking lot opening
    # ------------------------------------------------------------------

    async def async_call_gate(
        self,
        gate_id: str,
        *,
        call_type: str | None = "manualCall",
        user_location: dict[str, float] | None = None,
    ) -> Any:
        """Trigger a gate call via GET /gates/callNow."""
        params: dict[str, Any] = {"gateId": gate_id}
        if call_type:
            params["type"] = call_type
        if user_location is not None:
            params["userLocation"] = json.dumps(user_location, separators=(",", ":"))

        result = await self._get("/gates/callNow", params)
        if isinstance(result, str) and result in CALL_ERROR_MESSAGES:
            raise OpenGateCallError(result, CALL_ERROR_MESSAGES[result])
        return result

    async def async_is_gate_opened_succeed(self, gate_phone: str) -> Any:
        """Check whether the last call to a gate succeeded."""
        return await self._get("/gates/isGateOpenedSucceed", {"phone": gate_phone})

    async def async_open_parking_lot(
        self,
        latitude: float,
        longitude: float,
    ) -> dict[str, Any]:
        """Trigger a nearby parking lot barrier via POST /parkinglots/opengate."""
        result = await self._post(
            "/parkinglots/opengate",
            {
                "type": "app",
                "userLocation": {
                    "latitude": latitude,
                    "longitude": longitude,
                },
            },
        )
        if isinstance(result, dict):
            status = result.get("status")
            if isinstance(status, str) and status in PARKING_LOT_ERROR_MESSAGES:
                raise OpenGateCallError(status, PARKING_LOT_ERROR_MESSAGES[status])
            return result
        return {"result": result}

    # ------------------------------------------------------------------
    # Authorized customers & manager management
    # ------------------------------------------------------------------

    async def async_get_authorized_customers(
        self,
        address_id: str,
        gate_phone: str,
        *,
        sort: str = "endDate",
        show_only_end_subscription: bool = False,
    ) -> list[dict[str, Any]]:
        """List authorized phone numbers for an address/gate."""
        encoded_id = quote(address_id, safe="")
        result = await self._get(
            f"/addresses/allAuthorizedCustomers/{encoded_id}",
            {
                "sort": sort,
                "showOnlyEndSubscription": str(show_only_end_subscription).lower(),
                "gatePhone": gate_phone,
                "isApp": "true",
            },
        )
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []

    async def async_add_authorized_customer(
        self,
        *,
        address_id: str,
        phone: str,
        gate_phone: str,
        nickname: str = "",
        car_id: str = "",
        start_date: str | None = None,
        end_date: str | None = None,
        is_free_entrance: bool = False,
    ) -> Any:
        """Add an authorized customer phone number to a gate."""
        body: dict[str, Any] = {
            "_id": address_id,
            "phone": phone,
            "gatePhone": gate_phone,
            "nickname": nickname,
            "carId": car_id,
            "isFreeEntrance": is_free_entrance,
        }
        if start_date is not None:
            body["startDate"] = start_date
        if end_date is not None:
            body["endDate"] = end_date
        result = await self._put("/addresses/addPhoneToAuthorizedCustomers", body)
        if result == "notHaveCashForSms":
            raise OpenGateCallError(
                "notHaveCashForSms",
                "Insufficient SMS credit in OpenGate account to notify the authorized customer.",
            )
        return result

    async def async_remove_authorized_customer(
        self,
        *,
        address_id: str,
        phone: str,
        gate_phone: str,
    ) -> Any:
        """Remove an authorized customer phone number from a gate."""
        return await self._put(
            "/addresses/removeAuthorizedCustomer",
            {
                "_id": address_id,
                "phone": phone,
                "gatePhone": gate_phone,
            },
        )

    async def async_get_managers(self, address_id: str) -> list[dict[str, Any]]:
        """List parking managers for an address."""
        result = await self._get(
            "/addresses/getAllManagersParking",
            {"addressId": address_id, "comeFrom": "app"},
        )
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []

    async def async_add_manager(
        self,
        *,
        address_id: str,
        phone: str,
        nickname: str = "",
    ) -> Any:
        """Add a manager to an address."""
        return await self._put(
            "/addresses/addNewManagerToParking",
            {"_id": address_id, "phone": phone, "nickname": nickname},
        )

    async def async_remove_manager(
        self,
        *,
        address_id: str,
        phone: str,
    ) -> Any:
        """Remove a manager from an address."""
        result = await self._put(
            "/addresses/removeManagerFromParking",
            {"_id": address_id, "phone": phone},
        )
        if result == "managerIsAPlaceYouCantRemove":
            raise OpenGateCallError(
                "managerIsAPlaceYouCantRemove",
                "Removal request was sent to the installer; "
                "this manager cannot be removed directly.",
            )
        return result
