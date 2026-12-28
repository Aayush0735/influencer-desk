"""The contract every influencer data source implements."""

from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class SearchCriteria(BaseModel):
    niches: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    country: str | None = None
    city: str | None = None
    min_followers: int | None = None
    max_followers: int | None = None


class ProviderProfile(BaseModel):
    """None means the provider did not supply the value. Nothing downstream may guess it."""

    username: str
    full_name: str | None = None
    bio: str | None = None
    niche: list[str] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    city: str | None = None
    country: str | None = None
    languages: list[str] = Field(default_factory=list)
    reference: str | None = None


class ProviderMetrics(BaseModel):
    followers: int | None = None
    following: int | None = None
    posts_count: int | None = None
    engagement_rate: float | None = None
    avg_likes: float | None = None
    avg_comments: float | None = None
    audience: dict | None = None
    rate_min: int | None = None
    rate_currency: str | None = None


class ProviderContact(BaseModel):
    """Business contact details the profile owner publishes. Never inferred."""

    business_email: str | None = None
    business_phone: str | None = None


class SearchPage(BaseModel):
    usernames: list[str]
    next_cursor: str | None = None


class InfluencerDataProvider(ABC):
    name: str = ""
    label: str = ""
    simulated: bool = False

    @abstractmethod
    def search_influencers(self, criteria: SearchCriteria, cursor: str | None = None, limit: int = 50) -> SearchPage: ...

    @abstractmethod
    def get_profile(self, username: str) -> ProviderProfile: ...

    @abstractmethod
    def get_available_metrics(self, username: str) -> ProviderMetrics: ...

    @abstractmethod
    def get_contact_information(self, username: str) -> ProviderContact: ...

    def knows(self, username: str) -> bool:
        """True when this handle is part of a local dataset, even if its profile cannot be read."""
        return False

    def status(self) -> dict:
        """What this provider can do right now, for the Integrations page."""
        return {"name": self.name, "label": self.label, "configured": True, "simulated": self.simulated, "search": True, "note": ""}
