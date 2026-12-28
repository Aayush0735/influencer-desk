"""Every number shown in the product comes from these queries."""

from sqlalchemy import Select, distinct, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models import CampaignInfluencer as CI
from app.models import ContactDetail as CD
from app.models import (
    Influencer,
    Stage,
)
from app.models import InfluencerResponse as IR
from app.models import MessageStatus as M
from app.models import OutreachMessage as OM
from app.models import ResponseCategory as RC

POSITIVE = (RC.INTERESTED, RC.MORE_INFO, RC.SHARED_PHONE, RC.SHARED_EMAIL, RC.NEGOTIATING)


def funnel(db: Session, campaign_ids: list[int] | None = None, execution_id: str | None = None) -> dict:
    """`campaign_ids=None` means every campaign."""

    def scoped(query: Select, on=CI) -> Select:
        if on is not CI:
            query = query.join(CI, CI.id == on.campaign_influencer_id)
        if campaign_ids is not None:
            query = query.where(CI.campaign_id.in_(campaign_ids))
        if execution_id:
            query = query.where(CI.execution_id == execution_id)
        return query

    def n(query: Select) -> int:
        return db.scalar(query) or 0

    people = scoped(select(func.count()).select_from(CI))
    messages = scoped(select(func.count(distinct(OM.campaign_influencer_id))).select_from(OM), OM)
    sent = n(messages.where(OM.sent_at.is_not(None)))
    responders = scoped(select(func.count(distinct(IR.campaign_influencer_id))).select_from(IR), IR)
    contacted_ids = select(OM.campaign_influencer_id).where(OM.sent_at.is_not(None))
    replied = n(responders.where(IR.campaign_influencer_id.in_(contacted_ids)))

    contacts = select(func.count(distinct(CD.value_hash))).where(CD.validation_status == "valid_format")
    if campaign_ids is not None:
        contacts = contacts.where(CD.campaign_id.in_(campaign_ids))
    if execution_id:
        contacts = contacts.join(CI, (CI.influencer_id == CD.influencer_id) & (CI.campaign_id == CD.campaign_id)).where(CI.execution_id == execution_id)
    shared = contacts.where(CD.provenance == "provided")

    if campaign_ids is None and not execution_id:
        total = n(select(func.count()).select_from(Influencer))
    else:
        total = n(scoped(select(func.count(distinct(CI.influencer_id))).select_from(CI)))
    return {
        "total_influencers": total,
        "in_campaigns": n(people),
        "discovered": n(people.where(CI.origin == "discovery")),
        "uploaded": n(people.where(CI.origin == "upload")),
        "analysed": n(people.where(CI.overall_score.is_not(None))),
        "shortlisted": n(people.where(CI.shortlisted)),
        "failed": n(people.where(CI.stage == Stage.FAILED)),
        "messages_drafted": n(messages),
        "messages_approved": n(messages.where(OM.approved_at.is_not(None))),
        "messages_sent": sent,
        "messages_failed": n(messages.where(OM.status == M.FAILED)),
        "manual_required": n(messages.where(OM.status == M.MANUAL)),
        "responses": replied,
        "positive_responses": n(responders.where(IR.category.in_(POSITIVE))),
        "opted_out": n(responders.where(IR.category == RC.OPTED_OUT)),
        "pending_responses": sent - replied,
        "phones_collected": n(shared.where(CD.contact_type == "phone")),
        "emails_collected": n(shared.where(CD.contact_type == "email")),
        "public_contacts": n(contacts.where(CD.provenance == "publicly_listed")),
        "response_rate": round(replied / sent * 100, 1) if sent else None,
    }


def response_breakdown(db: Session, campaign_ids: list[int] | None = None) -> dict[str, int]:
    """One category per influencer: their latest reply. Contacted people without a reply count as No Response."""
    latest = (
        select(IR.campaign_influencer_id, IR.category, CI.campaign_id)
        .join(CI, CI.id == IR.campaign_influencer_id)
        .where(IR.category.is_not(None))
        .ext(distinct_on(IR.campaign_influencer_id))
        .order_by(IR.campaign_influencer_id, IR.received_at.desc(), IR.id.desc())
    )
    if campaign_ids is not None:
        latest = latest.where(CI.campaign_id.in_(campaign_ids))
    latest = latest.subquery()
    counts = dict(db.execute(select(latest.c.category, func.count()).group_by(latest.c.category)).all())
    result = {c.value: counts.get(c.value, 0) for c in RC}
    result[RC.NO_RESPONSE] = funnel(db, campaign_ids)["pending_responses"]
    return result
