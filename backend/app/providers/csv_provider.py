from sqlalchemy import select

from app.database.session import SessionLocal
from app.models import Influencer, InfluencerSource
from app.providers.memory import RecordProvider


class CSVDataProvider(RecordProvider):
    """Values the agency supplied in its own CSV or Excel files."""

    name = "csv"
    label = "Agency upload"

    def __init__(self, records: dict[str, dict] | None = None):
        self.records = records if records is not None else self._load()

    @staticmethod
    def _load() -> dict[str, dict]:
        with SessionLocal() as db:
            rows = db.execute(
                select(Influencer.username, InfluencerSource.data)
                .join(InfluencerSource, InfluencerSource.influencer_id == Influencer.id)
                .where(InfluencerSource.provider == "csv")
            )
            return {username: data for username, data in rows if data}

    def status(self) -> dict:
        return super().status() | {"note": f"{len(self.records)} uploaded profiles carry extra columns"}
