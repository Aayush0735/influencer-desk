"""Simulated sample files, so both demos can run from the dashboard without hunting for files on disk."""

import json

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.api.deps import AnyUser
from app.config import BACKEND_DIR

router = APIRouter(prefix="/samples", tags=["samples"])
FOLDER = BACKEND_DIR.parent / "sample_data"


@router.get("/briefs")
def briefs(_: AnyUser) -> list[dict]:
    return json.loads((FOLDER / "sample_briefs.json").read_text(encoding="utf-8"))["briefs"]


@router.get("/influencers.csv")
def influencers(_: AnyUser) -> FileResponse:
    return FileResponse(FOLDER / "sample_influencers.csv", media_type="text/csv", filename="sample_influencers.csv")


@router.get("/responses.csv")
def replies(_: AnyUser) -> FileResponse:
    return FileResponse(FOLDER / "sample_responses.csv", media_type="text/csv", filename="sample_responses.csv")
