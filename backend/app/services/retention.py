"""Deletes personal data that is older than the retention period, and erases one person on request."""

from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import CampaignInfluencer, ContactDetail, Influencer, InfluencerResponse, OutreachEvent, OutreachMessage, Upload
from app.utils.time import utcnow


def purge(db: Session, days: int, dry_run: bool) -> dict:
    """Removes contacts, reply text and leftover uploads. Categories and counts stay, so reports still add up."""
    cutoff = utcnow() - timedelta(days=days)
    contacts = ContactDetail.created_at < cutoff
    replies = (InfluencerResponse.received_at < cutoff) & InfluencerResponse.body.is_not(None)
    uploads = (Upload.created_at < utcnow() - timedelta(days=min(days, 7))) & (func.jsonb_array_length(Upload.rows) > 0)
    counts = {
        "contacts": db.scalar(select(func.count()).select_from(ContactDetail).where(contacts)),
        "reply_texts": db.scalar(select(func.count()).select_from(InfluencerResponse).where(replies)),
        "uploads": db.scalar(select(func.count()).select_from(Upload).where(uploads)),
    }
    if not dry_run:
        db.execute(delete(ContactDetail).where(contacts))
        db.execute(update(InfluencerResponse).where(replies).values(body=None, summary=None))
        db.execute(update(Upload).where(uploads).values(rows=[]))
    return counts


def erase(db: Session, influencer: Influencer) -> None:
    """Remove one person's personal data. The handle stays only on the suppression list, so they are not contacted again."""
    links = select(CampaignInfluencer.id).where(CampaignInfluencer.influencer_id == influencer.id)
    messages = select(OutreachMessage.id).where(OutreachMessage.campaign_influencer_id.in_(links))
    db.execute(delete(OutreachEvent).where(OutreachEvent.message_id.in_(messages)))
    db.delete(influencer)  # the database cascades to metrics, sources, campaign links, messages, replies and contacts
