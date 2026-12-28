"""Generic REST adapter for a licensed influencer-data vendor. A JSON mapping file describes the vendor's API."""

import json
from pathlib import Path

import httpx

from app.config import BACKEND_DIR, get_settings
from app.integrations.errors import NotConfigured
from app.integrations.http import request
from app.providers.base import (
    InfluencerDataProvider,
    ProviderContact,
    ProviderMetrics,
    ProviderProfile,
    SearchCriteria,
    SearchPage,
)


def dig(data: object, path: str | None) -> object:
    """Read 'a.b.c' from nested dictionaries. An empty path returns the data itself."""
    for key in (path or "").split("."):
        if key:
            data = data.get(key) if isinstance(data, dict) else None
    return data


class ThirdPartyProviderAdapter(InfluencerDataProvider):
    name = "third_party"

    def __init__(self, mapping: dict | None = None, transport: httpx.BaseTransport | None = None):
        s = self.settings = get_settings()
        self.label = s.third_party_name or "Third-party data vendor"
        self.transport = transport
        self.mapping = mapping or {}
        if not self.mapping and s.third_party_mapping_file:
            path = Path(s.third_party_mapping_file)
            self.mapping = json.loads((path if path.is_absolute() else BACKEND_DIR / path).read_text(encoding="utf-8"))

    @property
    def configured(self) -> bool:
        return bool(self.settings.third_party_base_url and self.settings.third_party_api_key and self.mapping)

    def _get(self, path: str, params: dict | None = None) -> dict:
        if not self.configured:
            raise NotConfigured("Set THIRD_PARTY_BASE_URL, THIRD_PARTY_API_KEY and THIRD_PARTY_MAPPING_FILE")
        header = self.mapping.get("auth_header", "Authorization")
        prefix = self.mapping.get("auth_prefix", "Bearer ")
        return request(
            "GET",
            self.settings.third_party_base_url.rstrip("/") + path,
            params=params,
            headers={header: prefix + self.settings.third_party_api_key},
            transport=self.transport,
        )

    def search_influencers(self, criteria: SearchCriteria, cursor: str | None = None, limit: int = 50) -> SearchPage:
        spec = self.mapping.get("search") or {}
        values = criteria.model_dump() | {"cursor": cursor, "limit": limit}
        params = {}
        for theirs, ours in (spec.get("params") or {}).items():
            value = values.get(ours)
            if value not in (None, [], ""):
                params[theirs] = ",".join(value) if isinstance(value, list) else value
        body = self._get(spec.get("path", "/search"), params)
        items = dig(body, spec.get("items")) or []
        names = [str(dig(i, spec.get("username", "username")) or "").lstrip("@").lower() for i in items]
        next_cursor = dig(body, spec.get("next_cursor")) if spec.get("next_cursor") else None
        return SearchPage(usernames=[n for n in names if n], next_cursor=str(next_cursor) if next_cursor else None)

    def _mapped(self, username: str) -> dict:
        spec = self.mapping.get("profile") or {}
        root = dig(self._get(spec.get("path", "/profiles/{username}").replace("{username}", username)), spec.get("root"))
        found = {ours: dig(root, theirs) for ours, theirs in (spec.get("fields") or {}).items()}
        return {k: v for k, v in found.items() if v not in (None, "", [])}

    def get_profile(self, username: str) -> ProviderProfile:
        r = self._mapped(username)
        for key in ("niche", "captions", "languages"):
            if isinstance(r.get(key), str):
                r[key] = [x.strip() for x in r[key].split(",")]
        return ProviderProfile(**{k: v for k, v in r.items() if k in ProviderProfile.model_fields} | {"username": username})

    def get_available_metrics(self, username: str) -> ProviderMetrics:
        return ProviderMetrics(**{k: v for k, v in self._mapped(username).items() if k in ProviderMetrics.model_fields})

    def get_contact_information(self, username: str) -> ProviderContact:
        return ProviderContact(**{k: v for k, v in self._mapped(username).items() if k in ProviderContact.model_fields})

    def status(self) -> dict:
        return super().status() | {"configured": self.configured, "note": "Needs a vendor licence that covers this use" if not self.configured else ""}
