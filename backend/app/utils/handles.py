"""Instagram handle parsing and validation."""

import re

HANDLE = re.compile(r"^(?!\.)(?!.*\.\.)[a-z0-9._]{1,30}(?<!\.)$")
URL = re.compile(r"^(?:https?://)?(?:www\.|m\.)?instagram\.com/([^/?#\s]+)/?(?:[?#].*)?$", re.I)
NOT_PROFILES = {"p", "reel", "reels", "explore", "stories", "tv", "accounts", "direct", "about"}


def parse_handle(raw: object) -> tuple[str | None, str | None]:
    """Return (handle, None) or (None, why it is invalid). Accepts @name, name and profile URLs."""
    text = str(raw).strip() if raw is not None else ""
    if not text or text.lower() in ("nan", "none", "null"):
        return None, "Empty username"
    match = URL.match(text)
    if match:
        text = match.group(1)
        if text.lower() in NOT_PROFILES:
            return None, "Link is not a profile URL"
    elif "/" in text or "://" in text:
        return None, "Not an Instagram profile URL"
    handle = text.lstrip("@").lower()
    if not handle:
        return None, "Empty username"
    if len(handle) > 30:
        return None, "Longer than 30 characters"
    if " " in handle:
        return None, "Contains spaces"
    if not HANDLE.match(handle):
        return None, "Only letters, numbers, underscores and single inner periods are allowed"
    return handle, None


def profile_url(handle: str) -> str:
    return f"https://www.instagram.com/{handle}/"
