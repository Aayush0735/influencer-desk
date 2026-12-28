"""Agent 9 (storage half): keeps influencer, campaign and contact records consistent."""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    CampaignInfluencer,
    ContactDetail,
    ContactProvenance,
    Influencer,
    InfluencerMetric,
    InfluencerSource,
)
from app.providers.registry import MergedProfile
from app.schemas.agents import ContactCheck
from app.utils.handles import profile_url
from app.utils.security import encrypt, keyed_hash
from app.utils.time import utcnow

PROFILE_FIELDS = (
    "full_name",
    "bio",
    "niche",
    "captions",
    "city",
    "country",
    "languages",
    "audience",
    "rate_min",
    "rate_currency",
    "followers",
    "following",
    "posts_count",
    "engagement_rate",
)
METRICS = ("followers", "following", "posts_count", "engagement_rate", "avg_likes", "avg_comments")


def profile_dict(i: Influencer) -> dict:
    return {"username": i.username, **{f: getattr(i, f) for f in PROFILE_FIELDS}}


def ensure_influencers(db: Session, usernames: Iterable[str], source: str) -> dict[str, int]:
    """Create missing influencers. Concurrent workflows may race here; the unique constraint settles it."""
    names = sorted(set(usernames))
    if not names:
        return {}
    db.execute(
        insert(Influencer)
        .values(
            [
                {
                    "username": n,
                    "platform": "instagram",
                    "profile_url": profile_url(n),
                    "source": source,
                    "niche": [],
                    "captions": [],
                    "languages": [],
                    "field_sources": {},
                    "verification_status": "unverified",
                    "is_simulated": False,
                }
                for n in names
            ]
        )
        .on_conflict_do_nothing(constraint="uq_influencer_platform_username")
    )
    return dict(db.execute(select(Influencer.username, Influencer.id).where(Influencer.username.in_(names))).all())


def link_to_campaign(db: Session, campaign_id: int, influencer_ids: Iterable[int], execution_id: str, origin: str) -> None:
    rows = [
        {
            "campaign_id": campaign_id,
            "influencer_id": i,
            "execution_id": execution_id,
            "origin": origin,
            "stage": "imported" if origin == "upload" else "discovered",
            "scores": {},
            "missing_fields": [],
            "flags": [],
            "suggested": False,
        }
        for i in influencer_ids
    ]
    if rows:
        db.execute(insert(CampaignInfluencer).values(rows).on_conflict_do_nothing(constraint="uq_campaign_influencer"))


def save_source(db: Session, influencer_id: int, provider: str, data: dict, reference: str | None = None) -> None:
    statement = insert(InfluencerSource).values(influencer_id=influencer_id, provider=provider, data=data, reference=reference)
    db.execute(statement.on_conflict_do_update(constraint="uq_source_influencer_provider", set_={"data": data, "reference": reference, "retrieved_at": utcnow()}))


def save_profile(db: Session, influencer: Influencer, merged: MergedProfile, verification: str) -> None:
    now = utcnow()
    for name in PROFILE_FIELDS:
        if name in merged.values:
            setattr(influencer, name, merged.values[name])
    influencer.field_sources = {**(influencer.field_sources or {}), **merged.sources}
    influencer.source = next(iter(merged.by_provider))
    influencer.is_simulated = influencer.is_simulated or merged.simulated
    influencer.verification_status = verification
    influencer.data_retrieved_at = now
    for provider, data in merged.by_provider.items():
        if provider != "csv":
            safe = {k: v for k, v in data.items() if not k.startswith("business_")}
            save_source(db, influencer.id, provider, safe, merged.references.get(provider))
    metrics = {m: merged.values.get(m) for m in METRICS}
    if any(v is not None for v in metrics.values()):
        db.add(InfluencerMetric(influencer_id=influencer.id, source=merged.sources.get("followers") or influencer.source, retrieved_at=now, **metrics))


def save_contact(
    db: Session, influencer_id: int, campaign_id: int, check: ContactCheck, provenance: ContactProvenance, source: str, response_id: int | None = None
) -> bool:
    """Returns False when this influencer already has the same value in this campaign."""
    digest = keyed_hash(f"{check.contact_type}:{check.value}")
    flags = list(check.flags)
    if db.scalar(select(ContactDetail.id).where(ContactDetail.value_hash == digest, ContactDetail.influencer_id != influencer_id).limit(1)):
        flags.append("Also given by another influencer")
    new_id = db.scalar(
        insert(ContactDetail)
        .values(
            influencer_id=influencer_id,
            campaign_id=campaign_id,
            response_id=response_id,
            contact_type=check.contact_type,
            value_encrypted=encrypt(check.value),
            value_hash=digest,
            provenance=provenance,
            source=source[:120],
            validation_status=check.validation_status,
            flags=flags,
        )
        .on_conflict_do_nothing(constraint="uq_contact")
        .returning(ContactDetail.id)
    )
    return new_id is not None
