"""Search over records held in memory. Shared by the CSV and mock providers."""

from app.integrations.errors import ProfileNotFound
from app.providers.base import (
    InfluencerDataProvider,
    ProviderContact,
    ProviderMetrics,
    ProviderProfile,
    SearchCriteria,
    SearchPage,
)


class RecordProvider(InfluencerDataProvider):
    records: dict[str, dict]

    def _record(self, username: str) -> dict:
        record = self.records.get(username.lower())
        if record is None:
            raise ProfileNotFound(f"{self.label} has no record for @{username}")
        return record

    def knows(self, username: str) -> bool:
        return username in self.records

    def search_influencers(self, criteria: SearchCriteria, cursor: str | None = None, limit: int = 50) -> SearchPage:
        hits = [u for u, r in sorted(self.records.items()) if matches(r, criteria)]
        start = int(cursor or 0)
        page = hits[start : start + limit]
        more = start + limit < len(hits)
        return SearchPage(usernames=page, next_cursor=str(start + limit) if more else None)

    def get_profile(self, username: str) -> ProviderProfile:
        r = self._record(username)
        return ProviderProfile(**{k: r[k] for k in ProviderProfile.model_fields if r.get(k) is not None} | {"username": username})

    def get_available_metrics(self, username: str) -> ProviderMetrics:
        r = self._record(username)
        return ProviderMetrics(**{k: r[k] for k in ProviderMetrics.model_fields if r.get(k) is not None})

    def get_contact_information(self, username: str) -> ProviderContact:
        r = self._record(username)
        return ProviderContact(business_email=r.get("business_email"), business_phone=r.get("business_phone"))


def matches(r: dict, c: SearchCriteria) -> bool:
    """Exclude only on values the record actually has; unknown values stay in and are reported as missing."""
    text = " ".join([r.get("bio") or "", *(r.get("captions") or []), *(r.get("niche") or [])]).lower()
    if c.niches or c.keywords:
        niche_hit = bool({n.lower() for n in r.get("niche") or []} & {n.lower() for n in c.niches})
        if not niche_hit and not any(k.lower() in text for k in c.keywords):
            return False
    if c.country and r.get("country") and r["country"].lower() != c.country.lower():
        return False
    if c.city and r.get("city") and r["city"].lower() != c.city.lower():
        return False
    followers = r.get("followers")
    if followers is not None:
        if c.min_followers is not None and followers < c.min_followers:
            return False
        if c.max_followers is not None and followers > c.max_followers:
            return False
    return True
