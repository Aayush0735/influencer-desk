"""Builds the configured providers and merges what they know about one profile."""

from collections.abc import Callable
from dataclasses import dataclass, field

from app.config import get_settings
from app.integrations.errors import IntegrationError, NotConfigured, NotSupported, ProfileNotFound
from app.providers.base import InfluencerDataProvider, ProviderContact, ProviderMetrics, ProviderProfile
from app.providers.csv_provider import CSVDataProvider
from app.providers.meta_provider import MetaGraphAPIProvider
from app.providers.mock_provider import MockDataProvider
from app.providers.third_party import ThirdPartyProviderAdapter
from app.utils.retry import RateLimiter, with_retry

FACTORIES: dict[str, Callable[[], InfluencerDataProvider]] = {
    "csv": CSVDataProvider,
    "mock": MockDataProvider,
    "meta": MetaGraphAPIProvider,
    "third_party": ThirdPartyProviderAdapter,
}
LOCAL = {"csv", "mock"}
_limiters: dict[str, RateLimiter] = {}


def limiter_for(name: str) -> RateLimiter:
    per_minute = 0 if name in LOCAL else get_settings().provider_rate_per_minute
    return _limiters.setdefault(name, RateLimiter(per_minute))


def build_providers() -> list[InfluencerDataProvider]:
    unknown = set(get_settings().data_provider_list) - set(FACTORIES)
    if unknown:
        raise NotConfigured(f"Unknown DATA_PROVIDERS: {', '.join(sorted(unknown))}")
    return [FACTORIES[name]() for name in get_settings().data_provider_list]


@dataclass
class MergedProfile:
    username: str
    values: dict = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)  # field -> provider name
    by_provider: dict[str, dict] = field(default_factory=dict)  # provider name -> fields it supplied
    references: dict[str, str | None] = field(default_factory=dict)
    simulated: bool = False
    retries: int = 0
    notes: list[str] = field(default_factory=list)


def lookup(username: str, providers: list[InfluencerDataProvider]) -> MergedProfile:
    """Ask each provider in order. The first value for a field wins; later providers only fill gaps.

    Raises ProfileNotFound when nobody knows the profile, or the last hard error when a provider that might have
    known it could not answer.
    """
    merged = MergedProfile(username)
    failure: IntegrationError | None = None

    def count_retry() -> None:
        merged.retries += 1

    for provider in providers:
        limiter = limiter_for(provider.name)

        def call(fn, provider=provider, limiter=limiter):
            def attempt():
                limiter.acquire()
                return fn(username)

            return with_retry(attempt, count_retry)

        try:
            profile: ProviderProfile = call(provider.get_profile)
            metrics: ProviderMetrics = call(provider.get_available_metrics)
            contact: ProviderContact = call(provider.get_contact_information)
        except (ProfileNotFound, NotSupported, NotConfigured) as exc:
            merged.notes.append(f"{provider.label}: {exc}")
            continue
        except IntegrationError as exc:
            merged.notes.append(f"{provider.label}: {exc}")
            failure = exc
            continue
        found = {k: v for part in (profile, metrics, contact) for k, v in part.model_dump().items() if v not in (None, [], "", {}) and k not in ("username", "reference")}
        merged.by_provider[provider.name] = found
        merged.references[provider.name] = profile.reference
        merged.simulated = merged.simulated or provider.simulated
        for key, value in found.items():
            if key not in merged.values:
                merged.values[key] = value
                merged.sources[key] = provider.name
    if not merged.by_provider:
        raise failure or ProfileNotFound(f"No configured provider has data for @{username}")
    return merged
