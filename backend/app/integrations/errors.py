"""Errors every external integration raises, so callers never depend on one vendor's error format."""


class IntegrationError(Exception):
    """Base class. `code` is a stable identifier shown in logs and the dashboard."""

    code = "integration_error"


class TransientError(IntegrationError):
    """Worth retrying: network failure, timeout, 5xx."""

    code = "temporary_failure"


class RateLimited(TransientError):
    code = "rate_limited"

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class AuthExpired(IntegrationError):
    code = "token_expired_or_invalid"


class PermissionMissing(IntegrationError):
    code = "permission_missing"


class ProfileNotFound(IntegrationError):
    code = "profile_not_available"


class NotSupported(IntegrationError):
    """The provider cannot do this at all. The message says what to do instead."""

    code = "not_supported"


class NotConfigured(IntegrationError):
    code = "not_configured"
