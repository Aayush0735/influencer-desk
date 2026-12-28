from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.agents.campaign_understanding import CampaignUnderstandingAgent
from app.agents.evaluation import rescore
from app.api.deps import DB, AnyUser, Editor, Runner, allowed_clients, campaign_for, client_for
from app.models import Campaign, Client, ClientMember, ExecutionStatus, Upload, WorkflowExecution, WorkflowType
from app.models import CampaignInfluencer as CI
from app.schemas.agents import CampaignRequirements, MessageSettings, ScoringWeights
from app.services import audit, metrics
from app.utils.taxonomy import CITIES, CITY_ALIASES, COUNTRIES, LANGUAGES, NICHES

router = APIRouter(tags=["campaigns"])
Name = Annotated[str, Field(min_length=2, max_length=200)]


class Filters(BaseModel):
    """Values chosen in the form. They override what the brief says."""

    niche: list[str] = []
    country: str | None = None
    city: str | None = None
    min_followers: int | None = Field(None, ge=0)
    max_followers: int | None = Field(None, ge=0)
    minimum_engagement_rate: float | None = Field(None, ge=0, le=100)
    language: list[str] = []
    audience_country: str | None = None
    budget_min: int | None = Field(None, ge=0)
    budget_max: int | None = Field(None, ge=0)
    budget_currency: str | None = Field(None, max_length=3)
    objective: str | None = Field(None, max_length=200)


class ClientIn(BaseModel):
    name: Name
    industry: str | None = Field(None, max_length=200)
    brand_voice: str | None = Field(None, max_length=1000)


class CampaignIn(BaseModel):
    client_id: int
    name: Name
    brief: str = Field("", max_length=10_000)
    filters: Filters = Filters()
    scoring_weights: ScoringWeights = ScoringWeights()
    message_settings: MessageSettings = MessageSettings()


class CampaignPatch(BaseModel):
    brief: str | None = Field(None, max_length=10_000)
    filters: Filters | None = None
    scoring_weights: ScoringWeights | None = None
    message_settings: MessageSettings | None = None


class BriefIn(BaseModel):
    name: str = "Draft"
    brief: str = Field(max_length=10_000)
    filters: Filters = Filters()


class DiscoverIn(BaseModel):
    target: int = Field(200, ge=1, le=2000)
    shortlist_size: int = Field(25, ge=1, le=500)


class ProcessUploadIn(BaseModel):
    upload_id: int
    mapping: dict[str, str | None]


def campaign_out(c: Campaign) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "brief": c.brief,
        "client_id": c.client_id,
        "client_name": c.client.name,
        "requirements": c.requirements,
        "filters": c.form_filters,
        "scoring_weights": {**ScoringWeights().model_dump(), **(c.scoring_weights or {})},
        "message_settings": c.message_settings,
        "created_at": c.created_at,
    }


@router.get("/options")
def options(_: AnyUser) -> dict:
    return {
        "niches": list(NICHES),
        "countries": list(COUNTRIES),
        "languages": LANGUAGES,
        "cities": sorted(c for c in CITIES if c not in CITY_ALIASES),
        "city_country": CITIES,
    }


@router.get("/clients")
def list_clients(db: DB, user: AnyUser) -> list[dict]:
    ids = allowed_clients(db, user)
    query = select(Client).order_by(Client.name)
    if ids is not None:
        query = query.where(Client.id.in_(ids))
    return [{"id": c.id, "name": c.name, "industry": c.industry, "brand_voice": c.brand_voice} for c in db.scalars(query)]


@router.post("/clients", status_code=201)
def create_client(body: ClientIn, db: DB, user: Editor) -> dict:
    if db.scalar(select(Client.id).where(func.lower(Client.name) == body.name.strip().lower())):
        raise HTTPException(409, "A client with this name already exists.")
    client = Client(name=body.name.strip(), industry=body.industry, brand_voice=body.brand_voice)
    db.add(client)
    db.flush()
    if user.role != "admin":
        db.add(ClientMember(client_id=client.id, user_id=user.id))
    audit.record(db, user.id, "client.created", "client", client.id)
    return {"id": client.id, "name": client.name}


@router.get("/campaigns")
def list_campaigns(db: DB, user: AnyUser) -> list[dict]:
    ids = allowed_clients(db, user)
    query = select(Campaign).order_by(Campaign.created_at.desc())
    if ids is not None:
        query = query.where(Campaign.client_id.in_(ids))
    latest = {}
    for e in db.scalars(select(WorkflowExecution).order_by(WorkflowExecution.created_at)):
        latest[e.campaign_id] = {"id": e.id, "status": e.status, "workflow_type": e.workflow_type}
    counts = dict(db.execute(select(CI.campaign_id, func.count()).group_by(CI.campaign_id)).all())
    return [campaign_out(c) | {"influencers": counts.get(c.id, 0), "latest_run": latest.get(c.id)} for c in db.scalars(query)]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, db: DB, user: Editor) -> dict:
    client = client_for(db, user, body.client_id)
    if db.scalar(select(Campaign.id).where(Campaign.client_id == client.id, func.lower(Campaign.name) == body.name.strip().lower())):
        raise HTTPException(409, "This client already has a campaign with that name.")
    campaign = Campaign(
        client_id=client.id,
        name=body.name.strip(),
        brief=body.brief,
        form_filters=body.filters.model_dump(exclude_none=True),
        scoring_weights=body.scoring_weights.model_dump(),
        message_settings=body.message_settings.model_dump(),
        created_by=user.id,
    )
    db.add(campaign)
    db.flush()
    audit.record(db, user.id, "campaign.created", "campaign", campaign.id)
    return campaign_out(campaign)


@router.post("/campaigns/parse-brief")
def parse_brief(body: BriefIn, _: Editor) -> dict:
    """Shows what the Campaign Understanding Agent reads in a brief, before anything is saved."""
    result = CampaignUnderstandingAgent().run(body.name, body.brief, body.filters.model_dump(exclude_none=True))
    return {"requirements": result.value.model_dump(), "engine": result.engine, "note": result.note}


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: int, db: DB, user: AnyUser) -> dict:
    return campaign_out(campaign_for(db, user, campaign_id)) | {"funnel": metrics.funnel(db, [campaign_id])}


@router.patch("/campaigns/{campaign_id}")
def update_campaign(campaign_id: int, body: CampaignPatch, db: DB, user: Editor) -> dict:
    campaign = campaign_for(db, user, campaign_id)
    if body.brief is not None:
        campaign.brief = body.brief
    if body.filters is not None:
        campaign.form_filters = body.filters.model_dump(exclude_none=True)
    if body.message_settings is not None:
        campaign.message_settings = body.message_settings.model_dump()
    if body.scoring_weights is not None:
        campaign.scoring_weights = body.scoring_weights.model_dump()
        reweight(db, campaign_id, body.scoring_weights)
    audit.record(db, user.id, "campaign.updated", "campaign", campaign.id, fields=list(body.model_fields_set))
    db.flush()
    return campaign_out(campaign)


def reweight(db, campaign_id: int, weights: ScoringWeights) -> None:
    """Apply new weights to scores that exist already. Arithmetic only, so no AI calls."""
    people = [c for c in db.scalars(select(CI).where(CI.campaign_id == campaign_id)) if c.scores]
    for ci in people:
        new = rescore(ci.scores, ci.flags, weights)
        ci.scores, ci.overall_score, ci.confidence, ci.recommendation = new["scores"], new["score"], new["confidence"], new["recommendation"]
    people.sort(key=lambda c: (c.recommendation == "Outside Requirements", c.overall_score is None, -(c.overall_score or 0), c.id))
    for position, ci in enumerate(people, start=1):
        ci.rank = position


def _launch(db, runner, user, campaign: Campaign, kind: WorkflowType, data: dict) -> dict:
    busy = db.scalar(
        select(WorkflowExecution.id)
        .where(WorkflowExecution.campaign_id == campaign.id, WorkflowExecution.status.in_([ExecutionStatus.QUEUED, ExecutionStatus.RUNNING]))
        .limit(1)
    )
    if busy:
        raise HTTPException(409, "This campaign already has a run in progress. Wait for it to pause or finish.")
    execution = WorkflowExecution(campaign_id=campaign.id, workflow_type=kind, input=data, started_by=user.id)
    db.add(execution)
    audit.record(db, user.id, "workflow.started", "campaign", campaign.id, workflow=kind)
    db.commit()  # the background thread must be able to see it
    runner.start(execution.id)
    return {"execution_id": execution.id}


@router.post("/campaigns/{campaign_id}/discover", status_code=202)
def discover(campaign_id: int, body: DiscoverIn, db: DB, user: Editor, runner: Runner) -> dict:
    campaign = campaign_for(db, user, campaign_id)
    if not campaign.brief.strip() and not campaign.form_filters.get("niche"):
        raise HTTPException(422, "Add a campaign brief or choose a niche first.")
    return _launch(db, runner, user, campaign, WorkflowType.DISCOVERY, body.model_dump())


@router.post("/campaigns/{campaign_id}/process-upload", status_code=202)
def process_upload(campaign_id: int, body: ProcessUploadIn, db: DB, user: Editor, runner: Runner) -> dict:
    campaign = campaign_for(db, user, campaign_id)
    upload = db.get(Upload, body.upload_id)
    if not upload or (upload.created_by != user.id and user.role != "admin"):
        raise HTTPException(404, "Upload not found.")
    if not upload.rows:
        raise HTTPException(409, "This file was already processed. Upload it again to use it in another campaign.")
    if body.mapping.get("username") not in upload.columns:
        raise HTTPException(422, "Choose the column that holds the Instagram usernames.")
    if not campaign.requirements:
        req = CampaignUnderstandingAgent().run(campaign.name, campaign.brief, campaign.form_filters).value
        campaign.requirements = CampaignRequirements(**req.model_dump()).model_dump()
    return _launch(db, runner, user, campaign, WorkflowType.EXISTING, {"upload_id": upload.id, "mapping": body.mapping, "filename": upload.filename})
