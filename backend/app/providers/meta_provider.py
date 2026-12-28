"""Instagram Graph API, Business Discovery edge.

Reads public data of a *known* professional (Business or Creator) username. There is no endpoint that searches
for influencers, so search_influencers() refuses and says what to use instead.
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery
"""

import threading
import time

import httpx

from app.config import get_settings
from app.integrations.errors import NotConfigured, NotSupported, ProfileNotFound
from app.integrations.http import request
from app.providers.base import (
    InfluencerDataProvider,
    ProviderContact,
    ProviderMetrics,
    ProviderProfile,
    SearchCriteria,
    SearchPage,
)

FIELDS = "id,username,name,biography,followers_count,follows_count,media_count,media.limit(12){caption,like_count,comments_count,timestamp}"


class MetaGraphAPIProvider(InfluencerDataProvider):
    name = "meta"
    label = "Meta Graph API"

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.settings = get_settings()
        self.transport = transport
        self._cache: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.settings.meta_access_token and self.settings.meta_ig_user_id)

    def _discover(self, username: str) -> dict:
        if not self.configured:
            raise NotConfigured("Set META_ACCESS_TOKEN and META_IG_USER_ID")
        with self._lock:
            hit = self._cache.get(username)
            if hit and time.monotonic() - hit[0] < 300:
                return hit[1]
        s = self.settings
        body = request(
            "GET",
            f"https://graph.facebook.com/{s.meta_graph_version}/{s.meta_ig_user_id}",
            params={"fields": f"business_discovery.username({username}){{{FIELDS}}}"},
            headers={"Authorization": f"Bearer {s.meta_access_token}"},
            transport=self.transport,
        )
        data = body.get("business_discovery")
        if not data:
            raise ProfileNotFound("Not a professional account, age-gated, or does not exist")
        with self._lock:
            self._cache[username] = (time.monotonic(), data)
        return data

    def search_influencers(self, criteria: SearchCriteria, cursor: str | None = None, limit: int = 50) -> SearchPage:
        raise NotSupported("Meta offers no influencer search. Upload handles, or connect a licensed data vendor.")

    def get_profile(self, username: str) -> ProviderProfile:
        d = self._discover(username)
        media = (d.get("media") or {}).get("data") or []
        return ProviderProfile(
            username=username, full_name=d.get("name"), bio=d.get("biography"), captions=[m["caption"][:500] for m in media if m.get("caption")], reference=d.get("id")
        )

    def get_available_metrics(self, username: str) -> ProviderMetrics:
        d = self._discover(username)
        media = (d.get("media") or {}).get("data") or []
        # like_count is absent when the owner hides likes. Such posts cannot be counted.
        counted = [m for m in media if m.get("like_count") is not None]
        followers = d.get("followers_count")
        likes = comments = rate = None
        if counted:
            likes = sum(m["like_count"] for m in counted) / len(counted)
            comments = sum(m.get("comments_count") or 0 for m in counted) / len(counted)
            if followers:
                rate = round((likes + comments) / followers * 100, 2)
        return ProviderMetrics(
            followers=followers, following=d.get("follows_count"), posts_count=d.get("media_count"), engagement_rate=rate, avg_likes=likes, avg_comments=comments
        )

    def get_contact_information(self, username: str) -> ProviderContact:
        return ProviderContact()  # Business Discovery does not expose contact fields.

    def status(self) -> dict:
        return super().status() | {
            "configured": self.configured,
            "search": False,
            "note": "Looks up known Business and Creator accounts only. Meta offers no influencer search.",
        }
