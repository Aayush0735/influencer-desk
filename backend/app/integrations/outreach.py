"""Messaging integrations behind one interface. Nothing here works around platform limits."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta

import httpx

from app.config import get_settings
from app.integrations.errors import IntegrationError, NotConfigured
from app.integrations.http import request
from app.models import Influencer
from app.providers.mock_provider import load_dataset
from app.utils.time import utcnow


@dataclass
class Eligibility:
    allowed: bool
    reason: str


@dataclass
class SendResult:
    provider_message_id: str | None = None


class OutreachProvider(ABC):
    name = ""
    label = ""
    simulated = False

    @abstractmethod
    def check(self, influencer: Influencer) -> Eligibility:
        """May this account message this person right now?"""

    @abstractmethod
    def send(self, influencer: Influencer, body: str, attempt: int) -> SendResult: ...

    def status(self) -> dict:
        return {"name": self.name, "label": self.label, "configured": True, "simulated": self.simulated, "note": ""}


class SimulatedOutreachProvider(OutreachProvider):
    """Records a send without contacting anyone. Refuses real people, so demo activity cannot pass as real outreach."""

    name = "simulated"
    label = "Simulated sending"
    simulated = True

    def check(self, influencer: Influencer) -> Eligibility:
        if influencer.is_simulated:
            return Eligibility(True, "Simulated profile")
        return Eligibility(False, "Simulated sending is only for simulated profiles")

    def send(self, influencer: Influencer, body: str, attempt: int) -> SendResult:
        if load_dataset().get(influencer.username, {}).get("simulate") == "send_fails_once" and attempt == 1:
            raise IntegrationError("Simulated provider failure. Retrying will succeed.")
        return SendResult(f"sim-{influencer.username}-{attempt}")

    def status(self) -> dict:
        return super().status() | {"note": "Only for simulated profiles. Nobody is contacted."}


class MetaMessagingProvider(OutreachProvider):
    """Instagram Messaging API.

    Only the Instagram user can open a conversation. A business may answer within 24 hours of their last message, so this
    provider never sends a first contact.
    https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api
    """

    name = "meta"
    label = "Instagram Messaging API"
    WINDOW = timedelta(hours=24)

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self.transport = transport

    @property
    def configured(self) -> bool:
        s = get_settings()
        return bool(s.meta_messaging_token and s.meta_messaging_ig_id)

    def check(self, influencer: Influencer) -> Eligibility:
        if influencer.is_simulated:
            return Eligibility(False, "Simulated profiles are never sent to Meta")
        if not self.configured:
            return Eligibility(False, "Instagram messaging is not connected")
        if not influencer.ig_scoped_id or not influencer.last_inbound_at:
            return Eligibility(False, "Instagram lets a business reply only after the creator writes first")
        if utcnow() - influencer.last_inbound_at > self.WINDOW:
            return Eligibility(False, "The 24-hour reply window has closed")
        return Eligibility(True, "Inside the 24-hour reply window")

    def send(self, influencer: Influencer, body: str, attempt: int) -> SendResult:
        s = get_settings()
        if not self.configured:
            raise NotConfigured("Set META_MESSAGING_TOKEN and META_MESSAGING_IG_ID")
        data = request(
            "POST",
            f"https://graph.instagram.com/{s.meta_graph_version}/{s.meta_messaging_ig_id}/messages",
            json={"recipient": {"id": influencer.ig_scoped_id}, "message": {"text": body}},
            headers={"Authorization": f"Bearer {s.meta_messaging_token}"},
            transport=self.transport,
        )
        return SendResult(data.get("message_id"))

    def status(self) -> dict:
        return super().status() | {"configured": self.configured, "note": "Replies within 24 hours of a creator's message. First contact is always manual."}


FACTORIES = {"simulated": SimulatedOutreachProvider, "meta": MetaMessagingProvider}


def build_outreach_providers() -> list[OutreachProvider]:
    unknown = set(get_settings().outreach_provider_list) - set(FACTORIES)
    if unknown:
        raise NotConfigured(f"Unknown OUTREACH_PROVIDERS: {', '.join(sorted(unknown))}")
    return [FACTORIES[name]() for name in get_settings().outreach_provider_list]
