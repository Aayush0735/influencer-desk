import httpx
import pytest

from app.integrations.errors import AuthExpired, NotSupported, PermissionMissing, ProfileNotFound, RateLimited, TransientError
from app.providers.base import SearchCriteria
from app.providers.csv_provider import CSVDataProvider
from app.providers.meta_provider import MetaGraphAPIProvider
from app.providers.mock_provider import MockDataProvider, load_dataset
from app.providers.registry import lookup
from app.providers.third_party import ThirdPartyProviderAdapter
from app.utils.retry import RateLimiter, with_retry


def meta(monkeypatch, handler):
    p = MetaGraphAPIProvider(httpx.MockTransport(handler))
    monkeypatch.setattr(p.settings, "meta_access_token", "secret-token")
    monkeypatch.setattr(p.settings, "meta_ig_user_id", "42")
    return p


def test_dataset_is_large_and_marked_simulated():
    data = load_dataset()
    assert len(data) >= 30 and all(r["simulated"] and u.endswith("_sim") for u, r in data.items())


def test_mock_provider_never_invents_a_real_profile():
    with pytest.raises(ProfileNotFound):
        lookup("some_real_person", [MockDataProvider()])


def test_pagination_covers_everything_once():
    p, cursor, seen = MockDataProvider(), None, []
    while True:
        page = p.search_influencers(SearchCriteria(country="India"), cursor, 7)
        seen += page.usernames
        cursor = page.next_cursor
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == len(p.search_influencers(SearchCriteria(country="India"), None, 1000).usernames) > 40


def test_first_provider_wins_and_later_ones_fill_gaps():
    name = "aanya.fashion_sim"
    merged = lookup(name, [CSVDataProvider({name: {"followers": 5}}), MockDataProvider()])
    assert merged.values["followers"] == 5 and merged.sources["followers"] == "csv"
    assert merged.values["bio"] and merged.sources["bio"] == "mock"


def test_rate_limit_is_retried_then_succeeds():
    throttled = next(u for u, r in load_dataset().items() if r.get("simulate") == "rate_limit_once")
    merged = lookup(throttled, [MockDataProvider()])
    assert merged.retries == 1 and merged.values["followers"]


def test_meta_profile_and_engagement(monkeypatch):
    def handler(request):
        assert request.headers["authorization"] == "Bearer secret-token" and "secret-token" not in str(request.url)
        assert "business_discovery.username(brand)" in request.url.params["fields"]
        return httpx.Response(
            200,
            json={
                "business_discovery": {
                    "id": "9",
                    "name": "Brand",
                    "biography": "Hi",
                    "followers_count": 1000,
                    "follows_count": 10,
                    "media_count": 3,
                    "media": {"data": [{"like_count": 40, "comments_count": 10, "caption": "a"}, {"like_count": 20, "comments_count": 10}, {"comments_count": 99}]},
                }
            },
        )

    p = meta(monkeypatch, handler)
    m = p.get_available_metrics("brand")
    assert (m.followers, m.avg_likes, m.engagement_rate) == (1000, 30, 4.0)  # the post with hidden likes is left out
    assert p.get_contact_information("brand").business_email is None


@pytest.mark.parametrize(
    "status,body,error",
    [
        (400, {"error": {"code": 190, "message": "expired"}}, AuthExpired),
        (400, {"error": {"code": 4, "message": "limit"}}, RateLimited),
        (429, {}, RateLimited),
        (403, {"error": {"code": 10, "message": "permission"}}, PermissionMissing),
        (400, {"error": {"code": 110, "message": "no user"}}, ProfileNotFound),
        (503, {}, TransientError),
        (200, {}, ProfileNotFound),
    ],
)
def test_meta_errors(monkeypatch, status, body, error):
    with pytest.raises(error):
        meta(monkeypatch, lambda r: httpx.Response(status, json=body)).get_profile("x")


def test_meta_refuses_to_pretend_it_can_search():
    with pytest.raises(NotSupported, match="Upload handles"):
        MetaGraphAPIProvider().search_influencers(SearchCriteria())


def test_retry_gives_up_and_permanent_errors_are_not_repeated():
    calls = []

    def fail(error):
        calls.append(1)
        raise error

    with pytest.raises(RateLimited):
        with_retry(lambda: fail(RateLimited("x")))
    assert len(calls) == 4
    calls.clear()
    with pytest.raises(AuthExpired):
        with_retry(lambda: fail(AuthExpired("x")))
    assert len(calls) == 1


def test_rate_limiter_spaces_calls():
    import time

    limiter, start = RateLimiter(1200), time.monotonic()
    for _ in range(5):
        limiter.acquire()
    assert time.monotonic() - start >= 0.18


def test_third_party_mapping(monkeypatch):
    mapping = {
        "search": {"path": "/find", "items": "data.items", "username": "handle", "next_cursor": "data.next", "params": {"cat": "niches", "after": "cursor"}},
        "profile": {"path": "/p/{username}", "root": "data", "fields": {"followers": "stats.f", "niche": "tags"}},
    }

    def handler(request):
        if request.url.path == "/find":
            assert request.url.params["cat"] == "Fashion,Beauty"
            return httpx.Response(200, json={"data": {"items": [{"handle": "@One"}], "next": 2}})
        return httpx.Response(200, json={"data": {"stats": {"f": 123}, "tags": "Fashion, Beauty"}})

    p = ThirdPartyProviderAdapter(mapping, httpx.MockTransport(handler))
    monkeypatch.setattr(p.settings, "third_party_base_url", "https://vendor.example")
    monkeypatch.setattr(p.settings, "third_party_api_key", "k")
    page = p.search_influencers(SearchCriteria(niches=["Fashion", "Beauty"]))
    assert (page.usernames, page.next_cursor) == (["one"], "2")
    assert p.get_profile("one").niche == ["Fashion", "Beauty"] and p.get_available_metrics("one").followers == 123
