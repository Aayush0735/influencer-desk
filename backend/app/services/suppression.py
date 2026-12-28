from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CampaignInfluencer, Influencer, MessageStatus, OutreachMessage, Suppression


def is_suppressed(db: Session, username: str) -> bool:
    return db.scalar(select(Suppression.id).where(Suppression.username == username)) is not None


def suppressed_among(db: Session, usernames: list[str]) -> set[str]:
    return set(db.scalars(select(Suppression.username).where(Suppression.username.in_(usernames))))


def suppress(db: Session, username: str, reason: str, source: str, user_id: int | None = None) -> None:
    """Block a person in every campaign and withdraw their unsent messages."""
    db.execute(
        insert(Suppression)
        .values(platform="instagram", username=username, reason=reason[:255], source=source, created_by=user_id)
        .on_conflict_do_nothing(constraint="uq_suppression")
    )
    theirs = select(CampaignInfluencer.id).join(Influencer).where(Influencer.username == username)
    db.execute(
        update(OutreachMessage)
        .where(
            OutreachMessage.campaign_influencer_id.in_(theirs),
            OutreachMessage.status.in_([MessageStatus.PENDING, MessageStatus.APPROVED, MessageStatus.MANUAL, MessageStatus.FAILED]),
        )
        .values(status=MessageStatus.OPTED_OUT, next_follow_up_at=None)
    )
