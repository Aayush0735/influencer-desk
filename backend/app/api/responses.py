import csv

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, AnyUser, Editor, Runner, allowed_campaigns, campaign_for
from app.api.influencers import contact_out
from app.api.uploads import read_limited
from app.config import BACKEND_DIR
from app.models import CampaignInfluencer as CI
from app.models import ContactDetail, OutreachMessage, ResponseCategory
from app.models import InfluencerResponse as IR
from app.services import audit, metrics
from app.services import responses as service
from app.services.imports import ImportProblem, parse_file
from app.utils.security import decrypt
from app.utils.time import utcnow

router = APIRouter(tags=["responses"])
SAMPLE = BACKEND_DIR.parent / "sample_data" / "sample_responses.csv"
USERNAME = {"username", "instagram username", "handle", "instagram handle", "from"}
MESSAGE = {"message", "reply", "response", "text", "body"}


class ManualReply(BaseModel):
    campaign_influencer_id: int
    message: str = Field(min_length=1, max_length=5000)


class Review(BaseModel):
    category: ResponseCategory | None = None
    reviewed: bool = True


def response_out(r: IR) -> dict:
    ci = r.campaign_influencer
    return {
        "id": r.id,
        "campaign_id": ci.campaign_id,
        "campaign_name": ci.campaign.name,
        "influencer_id": ci.influencer_id,
        "username": ci.influencer.username,
        "body": r.body,
        "category": r.category,
        "summary": r.summary,
        "engine": r.engine,
        "requires_human_review": r.requires_human_review,
        "source": r.source,
        "received_at": r.received_at,
        "processed": r.processed_at is not None,
        "is_simulated": r.is_simulated,
    }


def _process(db, runner, campaign_id: int) -> int:
    db.commit()
    started = runner.process_responses(campaign_id)
    return started + service.process_late(db, campaign_id)


@router.get("/responses")
def list_responses(db: DB, user: AnyUser, campaign_id: int | None = None, category: str | None = None, needs_review: bool | None = None) -> dict:
    ids = allowed_campaigns(db, user, campaign_id)
    query = select(IR).join(CI).order_by(IR.received_at.desc(), IR.id.desc()).limit(500)
    if ids is not None:
        query = query.where(CI.campaign_id.in_(ids))
    if category:
        query = query.where(IR.category == category)
    if needs_review is not None:
        query = query.where(IR.requires_human_review.is_(needs_review))
    return {"items": [response_out(r) for r in db.scalars(query)], "breakdown": metrics.response_breakdown(db, ids)}


@router.post("/responses/import", status_code=202)
def import_responses(db: DB, user: Editor, runner: Runner, file: UploadFile, campaign_id: int = Form()) -> dict:
    campaign_for(db, user, campaign_id)
    try:
        columns, rows = parse_file(file.filename or "", read_limited(file))
    except ImportProblem as exc:
        raise HTTPException(422, str(exc)) from exc
    low = [c.strip().lower() for c in columns]
    name = next((i for i, c in enumerate(low) if c in USERNAME), None)
    text = next((i for i, c in enumerate(low) if c in MESSAGE), None)
    if name is None or text is None:
        raise HTTPException(422, "The file needs a 'username' column and a 'message' column.")
    result = service.import_rows(db, campaign_id, [{"username": r[name], "message": r[text]} for r in rows], "file import")
    audit.record(db, user.id, "responses.imported", "campaign", campaign_id, count=result["imported"])
    _process(db, runner, campaign_id)
    return result


@router.post("/campaigns/{campaign_id}/responses/simulate", status_code=202)
def simulate(campaign_id: int, db: DB, user: Editor, runner: Runner) -> dict:
    """Load the sample replies for simulated influencers in this campaign who have been contacted."""
    campaign_for(db, user, campaign_id)
    with SAMPLE.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    simulated = {c.influencer.username for c in db.scalars(select(CI).where(CI.campaign_id == campaign_id)) if c.influencer.is_simulated}
    result = service.import_rows(db, campaign_id, [r for r in rows if r["username"].lstrip("@") in simulated], "simulated replies")
    if not result["imported"] and not result["duplicates"]:
        raise HTTPException(409, "No contacted simulated influencer in this campaign has a sample reply.")
    _process(db, runner, campaign_id)
    return {"imported": result["imported"], "duplicates": result["duplicates"], "skipped": []}


@router.post("/responses/manual", status_code=202)
def manual_reply(body: ManualReply, db: DB, user: Editor, runner: Runner) -> dict:
    ci = db.get(CI, body.campaign_influencer_id)
    if not ci:
        raise HTTPException(404, "Influencer not found.")
    campaign_for(db, user, ci.campaign_id)
    if not db.scalar(select(func.count()).select_from(OutreachMessage).where(OutreachMessage.campaign_influencer_id == ci.id, OutreachMessage.sent_at.is_not(None))):
        raise HTTPException(409, "Record the outreach message as sent first.")
    if not service.store(db, ci, body.message, "entered by hand"):
        raise HTTPException(409, "This reply is already recorded.")
    audit.record(db, user.id, "response.entered", "campaign_influencer", ci.id)
    _process(db, runner, ci.campaign_id)
    return {"imported": 1}


@router.patch("/responses/{response_id}")
def review(response_id: int, body: Review, db: DB, user: Editor) -> dict:
    """A person's category replaces the agent's."""
    response = db.get(IR, response_id)
    if not response:
        raise HTTPException(404, "Response not found.")
    campaign_for(db, user, response.campaign_influencer.campaign_id)
    if response.processed_at is None:
        raise HTTPException(409, "This reply is still being processed.")
    if body.category and body.category != response.category:
        response.category, response.engine = body.category, "person"
        service.apply_outcome(db, response, user.id)
    response.requires_human_review = not body.reviewed
    audit.record(db, user.id, "response.reviewed", "response", response_id, category=response.category)
    return response_out(response)


def contact_for(db, user, contact_id: int) -> ContactDetail:
    contact = db.get(ContactDetail, contact_id)
    if not contact:
        raise HTTPException(404, "Contact not found.")
    if contact.campaign_id is not None:
        campaign_for(db, user, contact.campaign_id)
    elif user.role != "admin":
        raise HTTPException(404, "Contact not found.")
    return contact


@router.get("/contacts")
def list_contacts(db: DB, user: AnyUser, campaign_id: int | None = None) -> list[dict]:
    ids = allowed_campaigns(db, user, campaign_id)
    query = select(ContactDetail).order_by(ContactDetail.id.desc()).limit(1000)
    if ids is not None:
        query = query.where(ContactDetail.campaign_id.in_(ids))
    return [contact_out(c) for c in db.scalars(query)]


@router.post("/contacts/{contact_id}/reveal")
def reveal(contact_id: int, db: DB, user: Editor) -> dict:
    contact = contact_for(db, user, contact_id)
    audit.record(db, user.id, "contact.revealed", "contact", contact_id)
    return {"value": decrypt(contact.value_encrypted)}


@router.post("/contacts/{contact_id}/verify")
def verify(contact_id: int, db: DB, user: Editor) -> dict:
    """A person confirms that they reached the influencer with this detail."""
    contact = contact_for(db, user, contact_id)
    if contact.validation_status != "valid_format":
        raise HTTPException(409, "Only a contact with a valid format can be confirmed.")
    contact.verified_at, contact.verified_by = utcnow(), user.id
    audit.record(db, user.id, "contact.verified", "contact", contact_id)
    return contact_out(contact)
