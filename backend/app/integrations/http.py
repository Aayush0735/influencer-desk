"""Shared HTTP call with a timeout and uniform error mapping."""

import httpx

from app.config import get_settings
from app.integrations.errors import AuthExpired, IntegrationError, PermissionMissing, ProfileNotFound, RateLimited, TransientError

# Graph API error codes: https://developers.facebook.com/docs/graph-api/guides/error-handling
META_RATE = {4, 17, 32, 613, 80002, 80006}
META_AUTH = {102, 190}
META_TRANSIENT = {1, 2}
META_NOT_FOUND = {110, 24}


def request(method: str, url: str, *, transport: httpx.BaseTransport | None = None, **kwargs) -> dict:
    try:
        with httpx.Client(timeout=get_settings().provider_timeout_seconds, transport=transport) as client:
            response = client.request(method, url, **kwargs)
    except httpx.TransportError as exc:
        raise TransientError(f"Network error: {type(exc).__name__}") from exc
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_success:
        return body if isinstance(body, dict) else {"items": body}
    raise_for(response, body if isinstance(body, dict) else {})
    return {}


def raise_for(response: httpx.Response, body: dict) -> None:
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code")
    message = str(error.get("message") or f"HTTP {response.status_code}")[:300]
    try:
        retry_after = float(response.headers.get("retry-after", ""))
    except ValueError:
        retry_after = None
    if response.status_code == 429 or code in META_RATE:
        raise RateLimited(message, retry_after)
    if response.status_code == 401 or code in META_AUTH:
        raise AuthExpired(f"{message} (renew the access token)")
    if code in META_NOT_FOUND or response.status_code == 404:
        raise ProfileNotFound(message)
    if response.status_code == 403 or code in (3, 10) or (isinstance(code, int) and 200 <= code < 300):
        raise PermissionMissing(message)
    if response.status_code >= 500 or code in META_TRANSIENT:
        raise TransientError(message)
    raise IntegrationError(message)
