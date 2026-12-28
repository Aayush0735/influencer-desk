"""Incoming Instagram messages from Meta. Built from Meta's documentation; not yet tested with a live Meta app."""

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from app.api.deps import DB, Runner
from app.config import get_settings
from app.integrations.errors import IntegrationError
from app.integrations.http import request as http_request
from app.models import CampaignInfluencer as CI
from app.models import Influencer, OutreachMessage
from app.services import responses
from app.services.audit import record

router = APIRouter(prefix="/webhooks/instagram", tags=["webhooks"])
log = logging.getLogger(__name__)


@router.get("")
def verify(request: Request) -> Response:
    q, expected = request.query_params, get_settings().meta_webhook_verify_token
    if expected and q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), expected):
        return Response(q.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403, "Verification failed.")


def lookup_username(scoped_id: str) -> str | None:
    s = get_settings()
    try:
        return http_request(
            "GET",
            f"https://graph.instagram.com/{s.meta_graph_version}/{scoped_id}",
            params={"fields": "username"},
            headers={"Authorization": f"Bearer {s.meta_messaging_token}"},
        ).get("username")
    except IntegrationError as exc:
        log.warning("Could not look up the sender: %s", exc.code)
        return None


async def raw_body(request: Request) -> bytes:
    return await request.body()


@router.post("")
def receive(request: Request, raw: Annotated[bytes, Depends(raw_body)], db: DB, runner: Runner) -> dict:
    secret = get_settings().meta_app_secret
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(request.headers.get("x-hub-signature-256", ""), expected):
        raise HTTPException(403, "Invalid signature.")
    payload, touched = json.loads(raw), set()
    for entry in payload.get("entry", []):
        for item in entry.get("messaging", []):
            message, sender = item.get("message") or {}, str((item.get("sender") or {}).get("id") or "")
            if not sender or message.get("is_echo") or not message.get("text"):
                continue
            person = db.scalar(select(Influencer).where(Influencer.ig_scoped_id == sender))
            if not person and (username := lookup_username(sender)):
                person = db.scalar(select(Influencer).where(Influencer.username == username.lower(), Influencer.is_simulated.is_(False)))
                if person:
                    person.ig_scoped_id = sender
            if not person:
                continue  # someone outside our campaigns wrote to the brand; nothing is stored
            at = datetime.fromtimestamp(item.get("timestamp", 0) / 1000, UTC) if item.get("timestamp") else None
            person.last_inbound_at = at or datetime.now(UTC)
            # The latest campaign that contacted this person owns the reply.
            ci = db.scalar(
                select(CI)
                .join(OutreachMessage)
                .where(CI.influencer_id == person.id, OutreachMessage.sent_at.is_not(None))
                .order_by(OutreachMessage.sent_at.desc())
                .limit(1)
            )
            if ci and responses.store(db, ci, message["text"], "instagram webhook", at, message.get("mid")):
                touched.add(ci.campaign_id)
    record(db, None, "webhook.received", "campaign", None, campaigns=len(touched))
    db.commit()
    for campaign_id in touched:
        runner.process_responses(campaign_id)
        responses.process_late(db, campaign_id)
    return {"status": "ok"}
