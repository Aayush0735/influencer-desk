from typing import Literal

from fastapi import APIRouter
from sqlalchemy import func, or_, select

from app.api.deps import DB, Admin, AnyUser, allowed_campaigns, influencer_for
from app.api.messages import message_out
from app.models import CampaignInfluencer as CI
from app.models import (
    ContactDetail,
    InfluencerMetric,
    InfluencerResponse,
    InfluencerSource,
    OutreachMessage,
)
from app.models import Influencer as I
from app.services import audit
from app.services.retention import erase
from app.services.suppression import is_suppressed, suppress
from app.utils.security import decrypt, mask

router = APIRouter(prefix="/influencers", tags=["influencers"])
SORTS = {"score": CI.overall_score, "followers": I.followers, "engagement": I.engagement_rate, "rank": CI.rank, "username": I.username, "retrieved": I.data_retrieved_at}


def row_out(ci: CI) -> dict:
    i = ci.influencer
    return {
        "id": ci.id,
        "influencer_id": i.id,
        "campaign_id": ci.campaign_id,
        "campaign_name": ci.campaign.name,
        "username": i.username,
        "full_name": i.full_name,
        "profile_url": i.profile_url,
        "niche": i.niche,
        "city": i.city,
        "country": i.country,
        "followers": i.followers,
        "engagement_rate": i.engagement_rate,
        "score": ci.overall_score,
        "confidence": ci.confidence,
        "recommendation": ci.recommendation,
        "reason": ci.reason,
        "scores": ci.scores,
        "missing_fields": ci.missing_fields,
        "flags": ci.flags,
        "rank": ci.rank,
        "suggested": ci.suggested,
        "shortlisted": ci.shortlisted,
        "stage": ci.stage,
        "error": ci.error,
        "source": i.source,
        "is_simulated": i.is_simulated,
        "data_retrieved_at": i.data_retrieved_at,
        "execution_id": ci.execution_id,
    }


@router.get("")
def search(
    db: DB,
    user: AnyUser,
    campaign_id: int | None = None,
    execution_id: str | None = None,
    q: str | None = None,
    niche: str | None = None,
    country: str | None = None,
    city: str | None = None,
    min_followers: int | None = None,
    max_followers: int | None = None,
    min_engagement: float | None = None,
    min_score: float | None = None,
    recommendation: str | None = None,
    source: str | None = None,
    stage: str | None = None,
    shortlisted: bool | None = None,
    sort: Literal["score", "followers", "engagement", "rank", "username", "retrieved"] = "score",
    order: Literal["asc", "desc"] = "desc",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    query = select(CI).join(I)
    ids = allowed_campaigns(db, user, campaign_id)
    if ids is not None:
        query = query.where(CI.campaign_id.in_(ids))
    conditions = [
        (execution_id, CI.execution_id == execution_id),
        (niche, I.niche.contains([niche])),
        (country, I.country == country),
        (city, I.city == city),
        (min_followers, I.followers >= (min_followers or 0)),
        (max_followers, I.followers <= (max_followers or 0)),
        (min_engagement, I.engagement_rate >= (min_engagement or 0)),
        (min_score, CI.overall_score >= (min_score or 0)),
        (recommendation, CI.recommendation == recommendation),
        (source, I.source == source),
        (stage, CI.stage == stage),
    ]
    for value, condition in conditions:
        if value not in (None, ""):
            query = query.where(condition)
    if shortlisted is not None:
        query = query.where(CI.shortlisted.is_(shortlisted))
    if q:
        term = q.strip().lstrip("@").replace("%", r"\%").replace("_", r"\_")
        query = query.where(or_(I.username.ilike(f"%{term}%"), I.full_name.ilike(f"%{term}%")))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    column = SORTS[sort]
    size = min(max(page_size, 1), 500)
    query = query.order_by((column.asc() if order == "asc" else column.desc()).nulls_last(), CI.id).offset((max(page, 1) - 1) * size).limit(size)
    return {"total": total, "page": page, "page_size": size, "items": [row_out(c) for c in db.scalars(query)]}


@router.get("/{influencer_id}")
def detail(influencer_id: int, db: DB, user: AnyUser) -> dict:
    i = influencer_for(db, user, influencer_id)
    campaigns = allowed_campaigns(db, user)

    def mine(query, column):
        return query if campaigns is None else query.where(column.in_(campaigns))

    links = list(db.scalars(mine(select(CI).where(CI.influencer_id == i.id).order_by(CI.id.desc()), CI.campaign_id)))
    link_ids = [c.id for c in links]
    messages = list(db.scalars(select(OutreachMessage).where(OutreachMessage.campaign_influencer_id.in_(link_ids)).order_by(OutreachMessage.id)))
    replies = list(db.scalars(select(InfluencerResponse).where(InfluencerResponse.campaign_influencer_id.in_(link_ids)).order_by(InfluencerResponse.id)))
    contacts = db.scalars(mine(select(ContactDetail).where(ContactDetail.influencer_id == i.id).order_by(ContactDetail.id), ContactDetail.campaign_id))
    timeline = [{"at": c.created_at, "kind": "added", "text": f"Added to {c.campaign.name} by {c.origin}"} for c in links]
    timeline += [{"at": e.created_at, "kind": e.event_type, "text": e.detail} for m in messages if m.selected for e in m.events]
    timeline += [{"at": r.received_at, "kind": "reply", "text": r.body or "Text removed by the retention policy"} for r in replies]
    return {
        "profile": {
            k: getattr(i, k)
            for k in (
                "id",
                "username",
                "full_name",
                "profile_url",
                "bio",
                "niche",
                "city",
                "country",
                "languages",
                "audience",
                "followers",
                "following",
                "posts_count",
                "engagement_rate",
                "rate_min",
                "rate_currency",
                "captions",
                "field_sources",
                "source",
                "verification_status",
                "is_simulated",
                "data_retrieved_at",
            )
        }
        | {"opted_out": is_suppressed(db, i.username)},
        "metrics": [
            {"at": m.retrieved_at, "followers": m.followers, "engagement_rate": m.engagement_rate, "source": m.source}
            for m in db.scalars(select(InfluencerMetric).where(InfluencerMetric.influencer_id == i.id).order_by(InfluencerMetric.id))
        ],
        "sources": [
            {"provider": s.provider, "reference": s.reference, "fields": sorted(s.data), "retrieved_at": s.retrieved_at}
            for s in db.scalars(select(InfluencerSource).where(InfluencerSource.influencer_id == i.id))
        ],
        "campaigns": [row_out(c) | {"analysis_engine": c.analysis_engine} for c in links],
        "messages": [message_out(m) for m in messages],
        "responses": [{"id": r.id, "body": r.body, "category": r.category, "summary": r.summary, "received_at": r.received_at, "engine": r.engine} for r in replies],
        "contacts": [contact_out(c) for c in contacts],
        "timeline": sorted(timeline, key=lambda t: t["at"], reverse=True),
    }


def contact_out(c: ContactDetail) -> dict:
    return {
        "id": c.id,
        "influencer_id": c.influencer_id,
        "username": c.influencer.username,
        "type": c.contact_type,
        "masked": mask(c.contact_type, decrypt(c.value_encrypted)),
        "provenance": c.provenance,
        "source": c.source,
        "validation_status": c.validation_status,
        "flags": c.flags,
        "verified_at": c.verified_at,
        "created_at": c.created_at,
        "is_simulated": c.influencer.is_simulated,
        "campaign_id": c.campaign_id,
    }


@router.delete("/{influencer_id}", status_code=204)
def erase_influencer(influencer_id: int, db: DB, user: Admin) -> None:
    """Data-subject erasure. The handle is kept on the suppression list so the person is not contacted again."""
    person = influencer_for(db, user, influencer_id)
    suppress(db, person.username, "Erasure request", "admin", user.id)
    audit.record(db, user.id, "influencer.erased", "influencer", influencer_id)
    erase(db, person)
