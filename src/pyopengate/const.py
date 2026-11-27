"""Constants for pyopengate."""

from __future__ import annotations

API_BASE_URL = "https://api.opengate.io"

DEFAULT_EXT = "972"
DEFAULT_PLATFORM = "android"
DEFAULT_DEVICE_VERSION = "14"
DEFAULT_DEVICE_TYPE = "pyopengate"
DEFAULT_TIMEOUT_SECONDS = 15.0

# Matches the mobile app's 1 req/sec client-side POST throttle
POST_MIN_INTERVAL_SECONDS = 1.0

# Known error responses from GET /gates/callNow
CALL_ERROR_MESSAGES: dict[str, str] = {
    "trialEnd": "Subscription or trial has expired. Please renew in the OpenGate app.",
    "blocked": "Gate phone number was identified as non-gate and blocked by OpenGate.",
    "gateNotClooseToAddress": "Cannot open gates that are too far from the registered address.",
    "clocksModeIsActive_protectGate": (
        "Shabbat clock mode is active; gate opening is currently disabled."
    ),
    "limitedCallDistance": (
        "Distance limit is active; you must be close to the gate or provide coordinates."
    ),
}

# Known error statuses from POST /parkinglots/opengate
PARKING_LOT_ERROR_MESSAGES: dict[str, str] = {
    "notFrontOfParkinglot": "Not detected in front of an OpenGate parking lot barrier.",
    "notInTheCorrectSideOfGate": "Not on the correct side of the parking lot gate.",
}

# Subscription type labels
SUBSCRIPTION_LABELS: dict[str, str] = {
    "free": "Free / Trial",
    "family": "Family",
    "building": "Building",
    "parking": "Annual Parking",
    "parkinglot": "Paid Parking Lot",
}
