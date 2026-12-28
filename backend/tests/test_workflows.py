import io
from datetime import timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select, update

from app.agents.enrichment import ProfileEnrichmentAgent
from app.database.session import session_scope
from app.integrations.errors import AuthExpired, IntegrationError, RateLimited, TransientError
from app.integrations.outreach import MetaMessagingProvider, OutreachProvider, SendResult, SimulatedOutreachProvider
from app.models import (
    CampaignInfluencer,
    ContactDetail,
    ExecutionStatus,
    Influencer,
    InfluencerResponse,
    MessageStatus,
    OutreachEvent,
    OutreachMessage,
    Suppression,
    WorkflowExecution,
)
from app.services.messages import MessageRuleError, OutreachExecutionAgent
from app.services.suppression import suppress
from app.utils.time import utcnow
from app.workflows import nodes


def run_upload(api, file="sample_influencers.csv", cid=None):
    cid = cid or api.campaign()
    up = api.upload(file)
    return cid, api.post(f"/campaigns/{cid}/process-upload", {"upload_id": up["id"], "mapping": up["mapping"]}, 202)["execution_id"]


def approve_all(api, cid):
    ids = [m["id"] for m in api.get("/messages", campaign_id=cid, page_size=200)["items"]]
    return api.post("/messages/bulk", {"ids": ids, "action": "approve"})


def contacted(api):
    """A campaign whose 30 sample influencers were contacted, except the scripted failure."""
    cid, run = run_upload(api)
    api.wait(run, "waiting_message_approval")
    approve_all(api, cid)
    api.post(f"/executions/{run}/start-outreach", expect=202)
    api.wait(run, "waiting_responses")
    return cid, run


def test_demo_a_existing_database(manager):
    cid, run = run_upload(manager)
    state = manager.wait(run, "waiting_message_approval")
    f = state["funnel"]
    assert f["uploaded"] == f["in_campaigns"] == f["messages_drafted"] == 30 and f["analysed"] == 29  # one profile is unavailable
    assert state["retry_count"] == 2 and f["messages_sent"] == 0  # nothing leaves before approval
    items = manager.get("/messages", campaign_id=cid)["items"]
    manager.post(f"/messages/{items[0]['id']}/reject", {"reason": "Not a fit"})
    manager.post("/messages/bulk", {"ids": [m["id"] for m in items[1:21]], "action": "approve"})
    assert manager.post(f"/executions/{run}/start-outreach", expect=202)["approved"] == 20
    state = manager.wait(run, "waiting_responses")
    sent = state["funnel"]["messages_sent"]
    assert sent + state["funnel"]["messages_failed"] == 20 and sent >= 19

    manager.post(f"/campaigns/{cid}/responses/simulate", expect=202)
    state = manager.wait(run, "waiting_responses")
    f = state["funnel"]
    assert 0 < f["responses"] < sent and f["pending_responses"] == sent - f["responses"]
    assert f["phones_collected"] and f["emails_collected"] and f["response_rate"] == round(f["responses"] / sent * 100, 1)
    manager.post(f"/executions/{run}/close", expect=202)
    done = manager.wait(run, "completed")
    assert done["summary"]["funnel"] == done["funnel"] and done["summary"]["import"]["valid"] == 30
    assert {log["agent"] for log in done["logs"]} >= {
        "Profile Enrichment Agent",
        "Influencer Evaluation Agent",
        "Outreach Message Agent",
        "Outreach Execution Agent",
        "Response Analysis Agent",
        "Contact Verification Agent",
        "CRM and Reporting Agent",
    }
    book = load_workbook(io.BytesIO(manager.get("/reports/influencers", campaign_id=cid, format="xlsx").content))
    assert book.worksheets[0].max_row == 31 and book.worksheets[0]["P2"].value == "Yes"


def test_demo_b_discovery(manager):
    cid = manager.campaign()
    run = manager.post(f"/campaigns/{cid}/discover", {"target": 200, "shortlist_size": 10}, 202)["execution_id"]
    state = manager.wait(run, "waiting_shortlist_approval")
    assert state["requirements"]["niche"] == ["Fashion", "Lifestyle"] and state["funnel"]["messages_drafted"] == 0
    people = manager.get("/influencers", execution_id=run, sort="rank", order="asc", page_size=200)["items"]
    assert [p["rank"] for p in people] == list(range(1, len(people) + 1))
    known = [p for p in people if p["followers"] is not None]
    assert len(known) == len(people) - 1 and all(20_000 <= p["followers"] <= 100_000 and p["country"] == "India" for p in known)
    proposed = [p for p in people if p["suggested"]]
    assert len(proposed) == 10 and all(p["recommendation"] in ("Highly Recommended", "Recommended") for p in proposed)
    manager.post(f"/executions/{run}/approve-shortlist", {"approved_ids": [999_999]}, 422)
    manager.post(f"/executions/{run}/approve-shortlist", {"approved_ids": [p["id"] for p in proposed[:6]]}, 202)
    state = manager.wait(run, "waiting_message_approval")
    assert state["funnel"]["shortlisted"] == state["funnel"]["messages_drafted"] == 6
    approve_all(manager, cid)
    manager.post(f"/executions/{run}/start-outreach", expect=202)
    assert manager.wait(run, "waiting_responses")["funnel"]["messages_approved"] == 6
    # Discovery is incremental: a second run brings nobody back.
    again = manager.post(f"/campaigns/{cid}/discover", {}, 202)["execution_id"]
    assert manager.wait(again, "completed")["total_records"] == 0


def test_vague_brief_pauses_for_answers(manager):
    cid = manager.campaign(brief="We need some good influencers soon")
    run = manager.post(f"/campaigns/{cid}/discover", {}, 202)["execution_id"]
    assert manager.wait(run, "waiting_clarification")["requirements"]["missing_required"] == ["niche", "country"]
    manager.post(f"/executions/{run}/clarify", {"niche": ["Travel"]}, 202)
    manager.wait(run, "waiting_clarification")  # still one gap
    manager.post(f"/executions/{run}/clarify", {"country": "India"}, 202)
    assert manager.wait(run, "waiting_shortlist_approval")["total_records"] > 0


def test_unknown_people_stay_in_the_run_without_invented_data(manager):
    cid, run = run_upload(manager, "sample_influencers_messy.csv")
    manager.wait(run, "waiting_message_approval")
    [p] = manager.get("/influencers", campaign_id=cid, q="nobody.knows")["items"]
    assert (p["followers"], p["engagement_rate"], p["country"]) == (None, None, None)
    assert p["recommendation"] == "Insufficient Data" and p["is_simulated"] is False
    assert p["niche"] == ["Fashion"]  # the only thing the uploaded file said
    # A person who is not simulated is never 'sent' to by the simulator.
    [m] = manager.get("/messages", campaign_id=cid, q="nobody.knows")["items"]
    manager.post(f"/messages/{m['id']}/approve")
    assert manager.post(f"/messages/{m['id']}/send")["status"] == "manual_required"
    assert manager.post(f"/messages/{m['id']}/manual-sent")["provider"] == "manual"


def test_partial_failure_keeps_the_rest_and_can_be_retried(manager, monkeypatch):
    real, broken = ProfileEnrichmentAgent.run, {"on": True}

    def flaky(self, username, providers):
        if broken["on"] and username.startswith(("aanya", "riya", "kavya")):
            raise AuthExpired("token expired")
        return real(self, username, providers)

    monkeypatch.setattr(ProfileEnrichmentAgent, "run", flaky)
    cid, run = run_upload(manager)
    state = manager.wait(run, "waiting_message_approval")
    assert state["failed_records"] == 3 and state["funnel"]["analysed"] == 26
    log = next(entry for entry in state["logs"] if entry["stage"] == "profile_enrichment")
    assert log["status"] == "partial" and log["errors"][0]["code"] == "token_expired_or_invalid"
    broken["on"] = False
    retry = manager.post(f"/executions/{run}/retry-failed", expect=202)
    assert retry["records"] == 3
    assert manager.wait(retry["execution_id"], "waiting_message_approval")["funnel"]["analysed"] == 3
    assert manager.get(f"/executions/{run}")["funnel"]["analysed"] == 26


def test_crash_then_resume_from_checkpoint(manager, client, monkeypatch):
    """The process dies during message writing. Resume must not repeat enrichment or lose results."""
    calls, real = [], ProfileEnrichmentAgent.run
    monkeypatch.setattr(ProfileEnrichmentAgent, "run", lambda self, u, p: (calls.append(u), real(self, u, p))[1])
    monkeypatch.setattr(nodes, "message_settings", lambda c: (_ for _ in ()).throw(RuntimeError("power cut")))
    cid, run = run_upload(manager)
    assert "power cut" in manager.wait(run, "failed")["error"]
    enriched = len(calls)
    monkeypatch.undo()
    with session_scope() as db:  # what a restart finds
        db.execute(update(WorkflowExecution).values(status=ExecutionStatus.RUNNING))
    assert client.app.state.runner.recover() == 1
    assert manager.get(f"/executions/{run}")["status"] == "interrupted"
    manager.post(f"/executions/{run}/resume", expect=202)
    state = manager.wait(run, "waiting_message_approval")
    assert state["funnel"]["messages_drafted"] == 30 and len(calls) == enriched == 30
    assert [entry["stage"] for entry in state["logs"]].count("profile_enrichment") == 1


def test_waiting_run_survives_a_new_server_process(manager, client):
    from app.workflows.runner import WorkflowRunner

    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    approve_all(manager, cid)
    other = WorkflowRunner()
    try:
        assert other.recover() == 0
        other.answer(run, ExecutionStatus.WAITING_MESSAGES, {"user_id": None}).result(30)
    finally:
        other.close()
    assert manager.get(f"/executions/{run}")["status"] == "waiting_responses"


def test_actions_out_of_turn_are_refused(manager):
    _, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    manager.post(f"/executions/{run}/close", expect=409)
    manager.post(f"/executions/{run}/resume", expect=409)
    manager.post(f"/executions/{run}/start-outreach", expect=422)  # nothing approved
    manager.post(f"/executions/{run}/cancel")
    manager.post(f"/executions/{run}/cancel", expect=409)


# ---- Messages and sending


def first_message(api, cid):
    return api.get("/messages", campaign_id=cid)["items"][0]


def test_editing_withdraws_approval(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    m = first_message(manager, cid)
    manager.post(f"/messages/{m['id']}/send", expect=409)
    manager.post(f"/messages/{m['id']}/approve")
    edited = manager.patch(f"/messages/{m['id']}", {"body": m["body"] + " PS: hello"})
    assert edited["status"] == "pending_approval" and edited["engine"].endswith("+edited")
    manager.post(f"/messages/{m['id']}/send", expect=409)
    manager.patch(f"/messages/{m['id']}", {"body": "Hi [Creator Name] from Aurora Threads"})
    manager.post(f"/messages/{m['id']}/approve", expect=409)


def test_text_changed_behind_the_api_is_not_sent(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    m = first_message(manager, cid)
    manager.post(f"/messages/{m['id']}/approve")
    with session_scope() as db:
        db.get(OutreachMessage, m["id"]).body = "Something else"
    with pytest.raises(MessageRuleError, match="approval"):
        OutreachExecutionAgent([SimulatedOutreachProvider()]).dispatch(m["id"])


def test_one_message_per_influencer(manager):
    cid, run = contacted(manager)
    sent = next(m for m in manager.get("/messages", campaign_id=cid, page_size=200)["items"] if m["status"] == "sent")
    other = next(v for v in sent["variants"] if v["id"] != sent["id"])
    manager.post(f"/messages/{other['id']}/approve", expect=409)
    manager.post(f"/messages/{sent['id']}/send", expect=409)


class FakeProvider(OutreachProvider):
    name = "fake"
    simulated = True

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def check(self, influencer):
        from app.integrations.outreach import Eligibility

        return Eligibility(True, "")

    def send(self, influencer, body, attempt):
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if isinstance(outcome, Exception):
            raise outcome
        return SendResult("ref-1")


@pytest.mark.parametrize(
    "outcomes,status,calls",
    [
        ([RateLimited("slow down"), RateLimited("slow down")], "sent", 3),  # refused before sending: safe to repeat
        ([RateLimited("x")] * 9, "failed", 4),
        ([TransientError("timeout")], "failed", 1),  # may have been delivered: never repeated
        ([IntegrationError("rejected")], "failed", 1),
        ([KeyError("bug")], "failed", 1),
    ],
)
def test_provider_failures(manager, outcomes, status, calls):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    m = first_message(manager, cid)
    manager.post(f"/messages/{m['id']}/approve")
    provider = FakeProvider(*outcomes)
    assert OutreachExecutionAgent([provider]).dispatch(m["id"]) == status and provider.calls == calls
    row = first_message(manager, cid)
    assert row["status"] == status and bool(row["error"]) == (status == "failed")


def test_crash_while_sending_is_never_resent(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    m = first_message(manager, cid)
    manager.post(f"/messages/{m['id']}/approve")
    with session_scope() as db:
        db.get(OutreachMessage, m["id"]).status = MessageStatus.SENDING
    provider = FakeProvider()
    assert OutreachExecutionAgent([provider]).dispatch(m["id"]) == "failed" and provider.calls == 0


def test_opt_out_blocks_every_campaign(manager):
    cid, run = contacted(manager)
    two, other = run_upload(manager, cid=manager.campaign("Second"))
    manager.wait(other, "waiting_message_approval")
    approve_all(manager, two)
    manager.post(f"/campaigns/{cid}/responses/simulate", expect=202)
    manager.wait(run, "waiting_responses")
    with session_scope() as db:
        blocked = set(db.scalars(select(Suppression.username)))
    assert blocked
    for name in blocked:
        assert manager.get("/messages", campaign_id=two, q=name)["items"][0]["status"] == "opted_out"
    _, third = run_upload(manager, cid=manager.campaign("Third"))
    manager.wait(third, "waiting_message_approval")
    assert manager.get(f"/executions/{third}")["total_records"] == 30 - len(blocked)


def test_suppressed_between_approval_and_sending(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    m = first_message(manager, cid)
    manager.post(f"/messages/{m['id']}/approve")
    with session_scope() as db:
        db.add(Suppression(username=m["username"], reason="x", source="x"))
    provider = FakeProvider()
    assert OutreachExecutionAgent([provider]).dispatch(m["id"]) == "opted_out" and provider.calls == 0


def test_meta_never_opens_a_conversation(monkeypatch):
    p = MetaMessagingProvider()
    monkeypatch.setattr(MetaMessagingProvider, "configured", True)
    person = Influencer(username="real", is_simulated=False)
    assert "writes first" in p.check(person).reason
    person.ig_scoped_id, person.last_inbound_at = "1", utcnow() - timedelta(hours=25)
    assert "closed" in p.check(person).reason
    person.last_inbound_at = utcnow() - timedelta(hours=1)
    assert p.check(person).allowed
    person.is_simulated = True
    assert not p.check(person).allowed


# ---- Replies


def test_response_import_is_idempotent_and_explains_skips(manager):
    cid, run = contacted(manager)
    body = b"username,message\n@aanya.fashion_sim,Yes interested\n@stranger,Hello\n,Hi\n@riya.fashion_sim,\n"

    def send():
        return manager.call("POST", "/responses/import", 202, data={"campaign_id": cid}, files={"file": ("r.csv", body)})

    first = send()
    assert first["imported"] == 1 and [s["reason"] for s in first["skipped"]] == ["Not in this campaign", "Empty username", "Empty message"]
    manager.wait(run, "waiting_responses")
    assert send() | {"skipped": []} == {"imported": 0, "duplicates": 1, "skipped": []}


def test_reply_after_the_run_finished_is_still_processed(manager):
    cid, run = contacted(manager)
    manager.post(f"/executions/{run}/close", expect=202)
    manager.wait(run, "completed")
    [p] = manager.get("/influencers", campaign_id=cid, q="aanya")["items"]
    manager.post("/responses/manual", {"campaign_influencer_id": p["id"], "message": "Mail aanya.new@example.com"}, 202)
    [r] = manager.get("/responses", campaign_id=cid)["items"]
    assert r["category"] == "Shared Email" and r["processed"]


def test_person_can_correct_a_category(manager):
    cid, run = contacted(manager)
    [p] = manager.get("/influencers", campaign_id=cid, q="aanya")["items"]
    manager.post("/responses/manual", {"campaign_influencer_id": p["id"], "message": "hmm"}, 202)
    manager.wait(run, "waiting_responses")
    [r] = manager.get("/responses", campaign_id=cid)["items"]
    assert r["requires_human_review"]
    fixed = manager.patch(f"/responses/{r['id']}", {"category": "Opted Out"})
    assert fixed["engine"] == "person" and not fixed["requires_human_review"]
    assert [s["username"] for s in manager.get("/suppressions")] == ["aanya.fashion_sim"]


def test_contacts_are_encrypted_masked_and_deduplicated(manager, viewer):
    cid, run = contacted(manager)
    for name, text in [("aanya", "Call +1 202-555-0177"), ("riya", "Call +1 202-555-0177"), ("ishaan", "number is 555-01")]:
        [p] = manager.get("/influencers", campaign_id=cid, q=name)["items"]
        manager.post("/responses/manual", {"campaign_influencer_id": p["id"], "message": text}, 202)
        manager.wait(run, "waiting_responses")
    contacts = {c["username"].split(".")[0]: c for c in manager.get("/contacts", campaign_id=cid) if c["provenance"] == "provided"}
    assert "Also given by another influencer" in contacts["riya"]["flags"]
    assert contacts["ishaan"]["validation_status"] == "incomplete"
    assert "0177" not in contacts["aanya"]["masked"] and contacts["aanya"]["verified_at"] is None
    with session_scope() as db:
        assert "202" not in db.scalar(select(ContactDetail.value_encrypted).where(ContactDetail.id == contacts["aanya"]["id"]))
    assert manager.post(f"/contacts/{contacts['aanya']['id']}/reveal")["value"] == "+12025550177"
    viewer.post(f"/contacts/{contacts['aanya']['id']}/reveal", expect=403)
    assert manager.post(f"/contacts/{contacts['aanya']['id']}/verify")["verified_at"]
    manager.post(f"/contacts/{contacts['ishaan']['id']}/verify", expect=409)
    assert manager.get("/dashboard", campaign_id=cid)["funnel"]["phones_collected"] == 1  # one distinct valid number
    assert "555-0177" not in viewer.get("/reports/contacts", campaign_id=cid, format="csv").text


def test_status_consistency_in_the_database(manager):
    cid, run = contacted(manager)
    with session_scope() as db:
        sent = db.scalar(select(func.count()).select_from(OutreachMessage).where(OutreachMessage.sent_at.is_not(None)))
        assert sent == db.scalar(select(func.count()).select_from(OutreachEvent).where(OutreachEvent.event_type == "sent")) == 29
        assert db.scalar(select(func.count()).select_from(CampaignInfluencer).where(CampaignInfluencer.stage == "contacted")) == 29
        assert db.scalar(select(func.count()).select_from(InfluencerResponse)) == 0
    [failed] = manager.get("/messages", campaign_id=cid, status="failed")["items"]
    assert manager.post(f"/messages/{failed['id']}/send")["status"] == "sent"


def test_suppress_is_repeatable():
    with session_scope() as db:
        suppress(db, "someone", "a", "b")
        suppress(db, "someone", "a", "b")
        assert db.scalar(select(func.count()).select_from(Suppression)) == 1
