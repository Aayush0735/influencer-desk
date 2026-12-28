"""Stores incoming replies and applies what the Response Analysis and Contact Verification agents find."""

import hashlib
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agents.contact_verification import ContactVerificationAgent
from app.agents.response_analysis import ResponseAnalysisAgent
from app.models import (
    CampaignInfluencer,
    ContactProvenance,
    ExecutionStatus,
    Influencer,
    InfluencerResponse,
    OutreachMessage,
    Stage,
    WorkflowExecution,
)
from app.models import MessageStatus as M
from app.models import ResponseCategory as RC
from app.schemas.agents import ResponseAnalysis
from app.services import crm
from app.services.messages import event
from app.services.suppression import suppress
from app.utils.handles import parse_handle
from app.utils.taxonomy import COUNTRY_CODES
from app.utils.time import utcnow

NO_FOLLOW_UP = {RC.NOT_INTERESTED, RC.OPTED_OUT}


def store(db: Session, ci: CampaignInfluencer, text: str, source: str, received_at: datetime | None = None, external_id: str | None = None) -> bool:
    """Idempotent: importing the same file twice stores each reply once."""
    key = hashlib.sha256(f"{ci.id}|{external_id or ' '.join(text.split()).lower()}".encode()).hexdigest()
    # RETURNING is empty when the row already exists.
    new_id = db.scalar(
        insert(InfluencerResponse)
        .values(
            campaign_influencer_id=ci.id,
            body=text[:5000],
            source=source,
            dedupe_key=key,
            received_at=received_at or utcnow(),
            is_simulated=ci.influencer.is_simulated,
            requires_human_review=False,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(InfluencerResponse.id)
    )
    return new_id is not None


def import_rows(db: Session, campaign_id: int, rows: list[dict], source: str) -> dict:
    """Each row has username and message. Rows that cannot be matched are reported, not dropped silently."""
    found = {}
    for ci in db.scalars(select(CampaignInfluencer).where(CampaignInfluencer.campaign_id == campaign_id)):
        found[ci.influencer.username] = ci
    contacted = set(db.scalars(select(OutreachMessage.campaign_influencer_id).where(OutreachMessage.sent_at.is_not(None))))
    out = {"imported": 0, "duplicates": 0, "skipped": []}
    for number, row in enumerate(rows, start=2):
        handle, problem = parse_handle(row.get("username"))
        text = (row.get("message") or "").strip()
        ci = found.get(handle or "")
        if problem or not text:
            reason = problem or "Empty message"
        elif ci is None:
            reason = "Not in this campaign"
        elif ci.id not in contacted:
            reason = "Not contacted yet"
        else:
            out["imported" if store(db, ci, text, source) else "duplicates"] += 1
            continue
        out["skipped"].append({"row": number, "username": str(row.get("username") or "")[:60], "reason": reason})
    return out


def unprocessed(db: Session, execution_id: str) -> list[int]:
    return list(
        db.scalars(
            select(InfluencerResponse.id)
            .join(CampaignInfluencer)
            .where(CampaignInfluencer.execution_id == execution_id, InfluencerResponse.processed_at.is_(None), InfluencerResponse.body.is_not(None))
            .order_by(InfluencerResponse.id)
        )
    )


def region_for(influencer: Influencer) -> str | None:
    return COUNTRY_CODES.get(influencer.country or "")


def analyse(db: Session, response: InfluencerResponse, agent: ResponseAnalysisAgent) -> ResponseAnalysis:
    result = agent.run(response.body or "", region_for(response.campaign_influencer.influencer))
    response.category, response.summary, response.engine = result.response_category, result.summary, result.engine
    response.requires_human_review = result.requires_human_review
    return result


def save_contacts(db: Session, response: InfluencerResponse, phones: list[str], emails: list[str], agent: ContactVerificationAgent) -> int:
    ci = response.campaign_influencer
    saved = 0
    for check in [agent.phone(p, region_for(ci.influencer)) for p in phones] + [agent.email(e) for e in emails]:
        saved += crm.save_contact(db, ci.influencer_id, ci.campaign_id, check, ContactProvenance.PROVIDED, f"Reply via {response.source}", response.id)
        if check.validation_status != "valid_format":
            response.requires_human_review = True
    return saved


def apply_outcome(db: Session, response: InfluencerResponse, user_id: int | None = None) -> None:
    """Update the message and the campaign record, and honour opt-outs at once."""
    ci = response.campaign_influencer
    ci.stage = Stage.RESPONDED
    message = db.scalar(select(OutreachMessage).where(OutreachMessage.campaign_influencer_id == ci.id, OutreachMessage.sent_at.is_not(None)))
    if message:
        opted_out = response.category == RC.OPTED_OUT
        message.status = M.OPTED_OUT if opted_out else M.REPLIED
        if response.category in NO_FOLLOW_UP:
            message.next_follow_up_at = None
        event(message, "opted_out" if opted_out else "reply_received", response.category, user_id, response.source)
    if response.category == RC.OPTED_OUT:
        suppress(db, ci.influencer.username, "Asked not to be contacted", f"reply:{response.id}", user_id)
    response.processed_at = utcnow()


def process_late(db: Session, campaign_id: int) -> int:
    """Replies that arrive after a run has finished are handled directly, with the same agents."""
    late = list(
        db.scalars(
            select(InfluencerResponse)
            .join(CampaignInfluencer)
            .outerjoin(WorkflowExecution, WorkflowExecution.id == CampaignInfluencer.execution_id)
            .where(
                CampaignInfluencer.campaign_id == campaign_id,
                InfluencerResponse.processed_at.is_(None),
                InfluencerResponse.body.is_not(None),
                or_(WorkflowExecution.id.is_(None), WorkflowExecution.status.in_([ExecutionStatus.COMPLETED, ExecutionStatus.CANCELLED])),
            )
        )
    )
    analyst, checker = ResponseAnalysisAgent(), ContactVerificationAgent()
    for response in late:
        result = analyse(db, response, analyst)
        save_contacts(db, response, result.phone_numbers, result.emails, checker)
        apply_outcome(db, response)
    return len(late)
