"""Async Python client library for the OpenGate gate-opening API."""

from .client import OpenGateClient
from .const import (
    API_BASE_URL,
    CALL_ERROR_MESSAGES,
    DEFAULT_DEVICE_TYPE,
    DEFAULT_DEVICE_VERSION,
    DEFAULT_EXT,
    DEFAULT_PLATFORM,
    PARKING_LOT_ERROR_MESSAGES,
    SUBSCRIPTION_LABELS,
)
from .exceptions import (
    OpenGateAuthError,
    OpenGateCallError,
    OpenGateConnectionError,
    OpenGateError,
)
from .models import (
    OpenGateAccountSnapshot,
    OpenGateAddress,
    OpenGateCallRecord,
    OpenGateGate,
)

__version__ = "0.1.0"

__all__ = [
    "API_BASE_URL",
    "CALL_ERROR_MESSAGES",
    "DEFAULT_DEVICE_TYPE",
    "DEFAULT_DEVICE_VERSION",
    "DEFAULT_EXT",
    "DEFAULT_PLATFORM",
    "PARKING_LOT_ERROR_MESSAGES",
    "SUBSCRIPTION_LABELS",
    "OpenGateAccountSnapshot",
    "OpenGateAddress",
    "OpenGateAuthError",
    "OpenGateCallError",
    "OpenGateCallRecord",
    "OpenGateClient",
    "OpenGateConnectionError",
    "OpenGateError",
    "OpenGateGate",
    "__version__",
]
