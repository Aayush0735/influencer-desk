from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.agents.messaging import MessageGenerationAgent
from app.api.deps import DB, AnyUser, Editor, allowed_campaigns, campaign_for
from app.models import CampaignInfluencer as CI
from app.models import Influencer, InfluencerResponse
from app.models import MessageStatus as M
from app.models import OutreachMessage as OM
from app.schemas.agents import CampaignRequirements
from app.services import audit, crm
from app.services import messages as service
from app.services.messages import MessageRuleError, OutreachExecutionAgent
from app.workflows.nodes import add_drafts, message_settings

router = APIRouter(prefix="/messages", tags=["messages"])


class Edit(BaseModel):
    body: str = Field(max_length=4000)


class Reason(BaseModel):
    reason: str | None = Field(None, max_length=500)


class Bulk(BaseModel):
    ids: list[int] = Field(max_length=2000)
    action: Literal["approve", "reject"]


class FollowUp(BaseModel):
    at: datetime | None = None


def message_out(m: OM) -> dict:
    ci = m.campaign_influencer
    return {
        "id": m.id,
        "campaign_influencer_id": ci.id,
        "campaign_id": ci.campaign_id,
        "campaign_name": ci.campaign.name,
        "influencer_id": ci.influencer_id,
        "username": ci.influencer.username,
        "profile_url": ci.influencer.profile_url,
        "is_simulated": ci.influencer.is_simulated,
        "score": ci.overall_score,
        "variant": m.variant,
        "selected": m.selected,
        "body": m.body,
        "engine": m.engine,
        "language": m.language,
        "warnings": m.warnings,
        "status": m.status,
        "approved_at": m.approved_at,
        "provider": m.provider,
        "sent_at": m.sent_at,
        "attempts": m.attempts,
        "error": m.error,
        "next_follow_up_at": m.next_follow_up_at,
        "execution_id": ci.execution_id,
    }


def message_for(db, user, message_id: int) -> OM:
    message = db.scalar(select(OM).where(OM.id == message_id).with_for_update())
    if not message:
        raise HTTPException(404, "Message not found.")
    campaign_for(db, user, message.campaign_influencer.campaign_id)
    return message


def rule(fn):
    try:
        return fn()
    except MessageRuleError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
def list_messages(db: DB, user: AnyUser, campaign_id: int | None = None, status: str | None = None, q: str | None = None, page: int = 1, page_size: int = 50) -> dict:
    """One entry per influencer: the chosen message with its other versions, latest reply and last activity."""
    service.mark_follow_ups_due(db)
    base = select(OM).join(CI).join(Influencer).where(OM.selected)
    ids = allowed_campaigns(db, user, campaign_id)
    if ids is not None:
        base = base.where(CI.campaign_id.in_(ids))
    if q:
        base = base.where(Influencer.username.ilike(f"%{q.strip().lstrip('@')}%"))
    sub = base.subquery()
    counts = dict(db.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all())
    query = base.where(OM.status == status) if status else base
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    size = min(max(page_size, 1), 200)
    chosen = list(db.scalars(query.order_by(CI.campaign_id.desc(), CI.rank.nulls_last(), OM.id).offset((max(page, 1) - 1) * size).limit(size)))
    links = [m.campaign_influencer_id for m in chosen]
    variants: dict[int, list] = {}
    for v in db.scalars(select(OM).where(OM.campaign_influencer_id.in_(links)).order_by(OM.variant)):
        variants.setdefault(v.campaign_influencer_id, []).append(
            {"id": v.id, "variant": v.variant, "body": v.body, "selected": v.selected, "status": v.status, "warnings": v.warnings}
        )
    replies = {
        r.campaign_influencer_id: r
        for r in db.scalars(select(InfluencerResponse).where(InfluencerResponse.campaign_influencer_id.in_(links)).order_by(InfluencerResponse.id))
    }
    items = []
    for m in chosen:
        reply = replies.get(m.campaign_influencer_id)
        last = max([e.created_at for e in m.events] + ([reply.received_at] if reply else []), default=m.updated_at)
        items.append(
            message_out(m) | {"variants": variants[m.campaign_influencer_id], "response_category": reply.category if reply else None, "last_interaction_at": last}
        )
    return {"total": total, "page": page, "page_size": size, "counts": counts, "items": items}


@router.patch("/{message_id}")
def edit(message_id: int, body: Edit, db: DB, user: Editor) -> dict:
    message = message_for(db, user, message_id)
    rule(lambda: service.edit(db, message, body.body, user.id))
    audit.record(db, user.id, "message.edited", "message", message_id)
    db.flush()
    return message_out(message)


@router.post("/{message_id}/approve")
def approve(message_id: int, db: DB, user: Editor) -> dict:
    message = message_for(db, user, message_id)
    rule(lambda: service.approve(db, message, user.id))
    audit.record(db, user.id, "message.approved", "message", message_id)
    db.flush()
    return message_out(message)


@router.post("/{message_id}/reject")
def reject(message_id: int, body: Reason, db: DB, user: Editor) -> dict:
    message = message_for(db, user, message_id)
    rule(lambda: service.reject(message, user.id, body.reason))
    audit.record(db, user.id, "message.rejected", "message", message_id)
    db.flush()
    return message_out(message)


@router.post("/bulk")
def bulk(body: Bulk, db: DB, user: Editor) -> dict:
    done, problems = 0, []
    for message_id in dict.fromkeys(body.ids):
        message = message_for(db, user, message_id)
        try:
            if body.action == "approve":
                service.approve(db, message, user.id)
            else:
                service.reject(message, user.id)
            done += 1
        except MessageRuleError as exc:
            problems.append({"id": message_id, "username": message.campaign_influencer.influencer.username, "reason": str(exc)})
    audit.record(db, user.id, f"message.bulk_{body.action}", "message", None, count=done)
    return {"done": done, "problems": problems}


@router.post("/{message_id}/send")
def send(message_id: int, db: DB, user: Editor) -> dict:
    """Send one approved message, or retry a failed one, through a permitted integration."""
    message_for(db, user, message_id)
    audit.record(db, user.id, "message.send_requested", "message", message_id)
    db.commit()
    status = rule(lambda: OutreachExecutionAgent().dispatch(message_id, user.id))
    db.expire_all()
    return message_out(db.get(OM, message_id)) | {"result": status}


@router.post("/{message_id}/manual-sent")
def manual_sent(message_id: int, db: DB, user: Editor) -> dict:
    message = message_for(db, user, message_id)
    rule(lambda: service.record_manual_send(db, message, user.id))
    audit.record(db, user.id, "message.sent_manually", "message", message_id)
    db.flush()
    return message_out(message)


@router.post("/{message_id}/follow-up")
def follow_up(message_id: int, body: FollowUp, db: DB, user: Editor) -> dict:
    message = message_for(db, user, message_id)
    if message.sent_at is None or message.status == M.OPTED_OUT:
        raise HTTPException(409, "A follow-up date needs a sent message and an influencer who has not opted out.")
    message.next_follow_up_at = body.at
    if message.status == M.FOLLOW_UP:
        message.status = M.SENT
    service.event(message, "follow_up_set", body.at.date().isoformat() if body.at else "Cleared", user.id)
    db.flush()
    return message_out(message)


@router.post("/{message_id}/regenerate")
def regenerate(message_id: int, db: DB, user: Editor) -> dict:
    """Write new drafts with the campaign's current message settings. Replaces drafts that are not approved."""
    message = message_for(db, user, message_id)
    ci = message.campaign_influencer
    versions = list(db.scalars(select(OM).where(OM.campaign_influencer_id == ci.id)))
    if any(v.status not in (M.PENDING, M.REJECTED) for v in versions):
        raise HTTPException(409, "One version is already approved or sent.")
    settings = message_settings(ci.campaign)
    drafts = MessageGenerationAgent().run(crm.profile_dict(ci.influencer), CampaignRequirements(**ci.campaign.requirements), settings, ci.campaign.client.brand_voice)
    for v in versions:
        db.delete(v)
    db.flush()
    add_drafts(db, ci.id, drafts, settings)
    db.flush()
    return message_out(db.scalar(select(OM).where(OM.campaign_influencer_id == ci.id, OM.selected)))
