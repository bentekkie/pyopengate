"""Exceptions for pyopengate."""

from __future__ import annotations


class OpenGateError(Exception):
    """Base exception for OpenGate API errors."""


class OpenGateAuthError(OpenGateError):
    """Raised when authentication fails or uqid is invalid/expired."""


class OpenGateConnectionError(OpenGateError):
    """Raised when unable to connect to or parse response from OpenGate API."""


class OpenGateCallError(OpenGateError):
    """Raised when OpenGate rejects a gate, parking-lot, or management request."""

    def __init__(self, code: str, message: str | None = None) -> None:
        """Initialize with error code and human-readable message."""
        self.code = code
        super().__init__(message or f"OpenGate rejected the request: {code}")
