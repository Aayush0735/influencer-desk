import json
from functools import lru_cache
from pathlib import Path

from app.config import BACKEND_DIR
from app.integrations.errors import ProfileNotFound, RateLimited
from app.providers.base import ProviderProfile
from app.providers.memory import RecordProvider

DATASET = BACKEND_DIR.parent / "sample_data" / "mock_influencers.json"


@lru_cache
def load_dataset(path: Path = DATASET) -> dict[str, dict]:
    return {r["username"]: r for r in json.loads(path.read_text(encoding="utf-8"))["influencers"]}


class MockDataProvider(RecordProvider):
    """Fictional profiles for demos and tests.

    It only knows the handles in its dataset, so a real handle is never given invented data.
    """

    name = "mock"
    label = "Simulated dataset"
    simulated = True

    def __init__(self, records: dict[str, dict] | None = None):
        self.records = records if records is not None else load_dataset()
        self._throttled: set[str] = set()

    def get_profile(self, username: str) -> ProviderProfile:
        behaviour = self._record(username).get("simulate")
        if behaviour == "rate_limit_once" and username not in self._throttled:
            self._throttled.add(username)
            raise RateLimited("Simulated rate limit", retry_after=0)
        if behaviour == "unavailable":
            raise ProfileNotFound("Simulated private or deleted profile")
        return super().get_profile(username)

    def status(self) -> dict:
        return super().status() | {"note": f"{len(self.records)} fictional profiles, always labelled as simulated"}
