import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.config import get_settings
from app.database.session import session_scope
from app.models import AuditLog, CampaignInfluencer, ContactDetail, Influencer, InfluencerResponse
from app.services.reports import Report, safe, to_csv
from app.utils.time import utcnow
from tests.conftest import PASSWORD
from tests.test_workflows import approve_all, contacted, run_upload


def test_login_and_lockout(client, people):
    ok = client.post("/api/auth/login", json={"email": "Manager@Example.com", "password": PASSWORD})
    assert ok.status_code == 200 and "password_hash" not in ok.text
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    codes = [client.post("/api/auth/login", json={"email": "viewer@example.com", "password": "wrong"}).status_code for _ in range(9)]
    assert codes == [401] * 8 + [429]


def test_clients_are_isolated(manager, outsider, admin):
    cid, run = contacted(manager)
    [p] = manager.get("/influencers", campaign_id=cid, q="aanya")["items"]
    mid = manager.get("/messages", campaign_id=cid)["items"][0]["id"]
    for path in (
        f"/campaigns/{cid}",
        f"/executions/{run}",
        f"/influencers/{p['influencer_id']}",
        f"/dashboard?campaign_id={cid}",
        f"/reports/outreach?campaign_id={cid}",
        f"/messages?campaign_id={cid}",
        f"/responses?campaign_id={cid}",
        f"/contacts?campaign_id={cid}",
    ):
        outsider.get(path, 404)
        admin.get(path, 200)
    outsider.post(f"/messages/{mid}/approve", expect=404)
    outsider.post("/messages/bulk", {"ids": [mid], "action": "reject"}, 404)
    outsider.post(f"/executions/{run}/cancel", expect=404)
    outsider.post("/campaigns", {"client_id": 1, "name": "Sneaky"}, 404)
    assert outsider.get("/campaigns") == [] and outsider.get("/influencers")["total"] == 0 and outsider.get("/contacts") == []
    assert outsider.get("/dashboard")["funnel"]["total_influencers"] == 0
    assert outsider.get("/reports/contacts")["total"] == 0


def test_viewer_is_read_only(viewer, manager):
    cid = manager.campaign()
    viewer.get(f"/campaigns/{cid}", 200)
    viewer.post("/campaigns", {"client_id": 1, "name": "No"}, 403)
    viewer.post(f"/campaigns/{cid}/discover", {}, 403)
    viewer.get("/users", 403)
    manager.get("/audit", 403)


def test_campaign_validation(manager):
    manager.campaign("Same")
    manager.post("/campaigns", {"client_id": 1, "name": "same"}, 409)
    manager.post("/campaigns", {"client_id": 1, "name": "W", "scoring_weights": {"niche": 90}}, 422)
    empty = manager.campaign("Empty", brief="")
    manager.post(f"/campaigns/{empty}/discover", {}, 422)


def test_new_weights_rescore_without_a_new_run(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    before = manager.get("/influencers", campaign_id=cid, sort="username", order="asc")["items"]
    manager.patch(f"/campaigns/{cid}", {"scoring_weights": {"niche": 0, "engagement": 100, "location": 0, "followers": 0, "content": 0}})
    after = manager.get("/influencers", campaign_id=cid, sort="username", order="asc")["items"]
    assert [p["score"] for p in before] != [p["score"] for p in after]
    unknown = [p for p in after if "Engagement rate" in p["missing_fields"]]
    assert unknown and all(p["score"] is None and p["recommendation"] == "Insufficient Data" for p in unknown)


def test_filters_and_sorting(manager):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    r = manager.get("/influencers", campaign_id=cid, niche="Beauty", min_followers=20_000, sort="followers", order="asc")
    counts = [p["followers"] for p in r["items"]]
    assert counts and counts == sorted(counts) and min(counts) >= 20_000 and all("Beauty" in p["niche"] for p in r["items"])
    assert manager.get("/influencers", campaign_id=cid, q="_")["total"] == 30  # treated as text, not as a wildcard
    assert manager.get("/influencers", campaign_id=cid, q="%")["total"] == 0


@pytest.mark.parametrize("kind", ["influencers", "discovery", "outreach", "contacts", "responses", "conversion"])
def test_every_report_exports(manager, kind):
    cid, run = contacted(manager)
    manager.post(f"/campaigns/{cid}/responses/simulate", expect=202)
    manager.wait(run, "waiting_responses")
    data = manager.get(f"/reports/{kind}", campaign_id=cid)
    text = manager.get(f"/reports/{kind}", campaign_id=cid, format="csv").content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith(data["columns"][0])
    assert manager.get(f"/reports/{kind}", campaign_id=cid, format="xlsx").content[:2] == b"PK"
    if kind == "conversion":
        f = manager.get(f"/campaigns/{cid}")["funnel"]
        row = dict(zip(data["columns"], data["rows"][0], strict=True))
        assert (row["Sent"], row["Replied"], row["Phones shared"]) == (f["messages_sent"], f["responses"], f["phones_collected"])


def test_exports_neutralise_formulas():
    assert safe("=HYPERLINK(1)") == "'=HYPERLINK(1)" and safe("@SUM(1)").startswith("'") and safe("+12025550123") == "+12025550123" and safe(-5) == -5
    assert b"'=cmd" in to_csv(Report("x", ["a"], [["=cmd"]]))


def test_breakdown_adds_up_to_everyone_contacted(manager):
    cid, run = contacted(manager)
    manager.post(f"/campaigns/{cid}/responses/simulate", expect=202)
    manager.wait(run, "waiting_responses")
    d = manager.get("/dashboard", campaign_id=cid)
    assert sum(d["responses"].values()) == d["funnel"]["messages_sent"]


def test_retention_and_erasure(manager, admin):
    cid, run = contacted(manager)
    manager.post(f"/campaigns/{cid}/responses/simulate", expect=202)
    manager.wait(run, "waiting_responses")
    before = manager.get("/dashboard", campaign_id=cid)["responses"]
    old = utcnow() - timedelta(days=400)
    with session_scope() as db:
        db.execute(update(ContactDetail).values(created_at=old))
        db.execute(update(InfluencerResponse).values(received_at=old))
    preview = admin.post("/retention/purge", {"dry_run": True})
    assert preview["counts"]["contacts"] and manager.get("/contacts", campaign_id=cid)
    admin.post("/retention/purge", {"dry_run": False})
    assert manager.get("/contacts", campaign_id=cid) == [] and manager.get("/dashboard", campaign_id=cid)["responses"] == before
    [p] = manager.get("/influencers", campaign_id=cid, q="aanya")["items"]
    manager.call("DELETE", f"/influencers/{p['influencer_id']}", 403)
    admin.call("DELETE", f"/influencers/{p['influencer_id']}", 204)
    assert manager.get("/influencers", campaign_id=cid, q="aanya")["total"] == 0
    assert "aanya.fashion_sim" in [s["username"] for s in admin.get("/suppressions")]


def test_audit_trail_has_no_personal_data(manager, admin):
    cid, run = run_upload(manager)
    manager.wait(run, "waiting_message_approval")
    approve_all(manager, cid)
    actions = [a["action"] for a in admin.get("/audit")]
    assert "message.bulk_approve" in actions and "workflow.started" in actions
    with session_scope() as db:
        assert "@example.com" not in json.dumps([a.detail for a in db.scalars(select(AuditLog))])


def test_webhook(manager, client, monkeypatch):
    cid, run = contacted(manager)
    s = get_settings()
    monkeypatch.setattr(s, "meta_app_secret", "app-secret")
    monkeypatch.setattr(s, "meta_webhook_verify_token", "check")
    q = {"hub.mode": "subscribe", "hub.verify_token": "check", "hub.challenge": "77"}
    assert client.get("/api/webhooks/instagram", params=q).text == "77"
    assert client.get("/api/webhooks/instagram", params=q | {"hub.verify_token": "no"}).status_code == 403
    [p] = manager.get("/influencers", campaign_id=cid, q="aanya")["items"]
    with session_scope() as db:
        db.get(Influencer, p["influencer_id"]).ig_scoped_id = "555"
    raw = json.dumps(
        {
            "entry": [
                {
                    "messaging": [
                        {"sender": {"id": "555"}, "timestamp": 1_790_000_000_000, "message": {"mid": "m1", "text": "Yes, interested!"}},
                        {"sender": {"id": "555"}, "message": {"mid": "m2", "text": "echo", "is_echo": True}},
                    ]
                }
            ]
        }
    ).encode()

    def post(signature):
        return client.post("/api/webhooks/instagram", content=raw, headers={"X-Hub-Signature-256": signature}).status_code

    good = "sha256=" + hmac.new(b"app-secret", raw, hashlib.sha256).hexdigest()
    assert post("sha256=bad") == 403 and post(good) == 200
    manager.wait(run, "waiting_responses")
    assert post(good) == 200  # Meta repeats deliveries
    [r] = manager.get("/responses", campaign_id=cid)["items"]
    assert r["category"] == "Interested" and r["source"] == "instagram webhook"
    with session_scope() as db:
        assert db.scalar(select(CampaignInfluencer.stage).where(CampaignInfluencer.id == p["id"])) == "responded"


def test_weights_can_be_set_to_zero_and_back(manager):
    cid = manager.campaign()
    upload = manager.upload("sample_influencers.csv")
    manager.wait(manager.post(f"/campaigns/{cid}/process-upload", {"upload_id": upload["id"], "mapping": upload["mapping"]})["execution_id"], "waiting_message_approval")

    def scores():
        return {p["username"]: p["score"] for p in manager.get("/influencers", campaign_id=cid, page_size=100)["items"]}

    before = scores()
    manager.patch(f"/campaigns/{cid}", {"scoring_weights": {"niche": 0, "engagement": 55, "location": 20, "followers": 15, "content": 10}})
    assert scores() != before
    manager.patch(f"/campaigns/{cid}", {"scoring_weights": {"niche": 30, "engagement": 25, "location": 20, "followers": 15, "content": 10}})
    assert scores() == before
