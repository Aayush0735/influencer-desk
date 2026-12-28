"""The public demo service: the same agents, with no database, no key and only simulated people."""

import base64

import pytest
from fastapi.testclient import TestClient

from app.demo import app


@pytest.fixture(scope="module")
def ask():
    client = TestClient(app)

    def call(do: str, expect: int = 200, **body):
        r = client.post("/api/index", json={"do": do, **body})
        assert r.status_code == expect, r.text
        return r.json()

    call.start = client.get("/api/index").json()
    return call


def test_a_brief_becomes_simulated_scored_people_with_messages(ask):
    brief = ask.start["briefs"][0]
    req = ask("brief", name=brief["title"], text=brief["brief"])["requirements"]
    found = ask("discover", requirements=req, target=20)["found"]
    people = ask("enrich", names=list(found))["people"]
    assert people and all(p["is_simulated"] for p in people)
    items = [{"username": p["username"], **p["values"]} for p in people]
    scored = ask("evaluate", items=items, requirements=req)["results"]
    assert len(scored) == len(people) and all(e["reason"] for e in scored)
    drafts = ask("messages", items=items[:2], requirements=req, settings={"brand_name": "Aurora"})["results"]
    assert all("Aurora" in d["body"] for person in drafts for d in person)


def test_rescore_matches_a_new_evaluation(ask):
    person = ask("enrich", names=["naina.fashion_sim"])["people"][0]
    item, req = {"username": person["username"], **person["values"]}, {"niche": ["Fashion"], "country": "India"}
    weights = {"niche": 10, "engagement": 10, "location": 10, "followers": 10, "content": 60}
    first = ask("evaluate", items=[item], requirements=req)["results"][0]
    changed = ask("rescore", items=[{"scores": first["components"], "flags": first["flags"]}], weights=weights)["results"][0]
    assert changed["score"] == pytest.approx(ask("evaluate", items=[item], requirements=req, weights=weights)["results"][0]["overall_score"], abs=0.1)


def test_only_simulated_people_are_ever_sent_to(ask):
    results = ask("send", items=[{"username": "naina.fashion_sim", "body": "Hi", "attempt": 1}, {"username": "a_real_person", "body": "Hi", "attempt": 1}])["results"]
    assert [r["status"] for r in results] == ["sent", "manual_required"]


def test_unknown_people_are_not_invented(ask):
    person = ask("enrich", names=["nobody_has_this_name"])["people"][0]
    assert person["values"] == {} and person["note"]


def test_opt_out_and_contacts(ask):
    stop, shared = ask("replies", items=[{"text": "Please stop messaging me"}, {"text": "Interested! hello@example.com"}])["results"]
    assert stop["category"] == "Opted Out"
    assert shared["contacts"][0]["value"] == "hello@example.com" and shared["contacts"][0]["validation_status"] == "valid_format"


def test_upload_validate_and_export(ask):
    file = base64.b64encode(ask.start["influencers_csv"].encode()).decode()
    read = ask("upload", name="list.csv", file=file)
    checked = ask("validate", columns=read["columns"], rows=read["rows"], mapping=read["mapping"])
    assert checked["total"] == len(read["rows"]) == len(checked["valid"]) + len(checked["invalid"]) + len(checked["duplicates"])
    csv = base64.b64decode(ask("export", name="Outreach", columns=["Name"], rows=[["=1+1"]], format="csv")["content"]).decode("utf-8-sig")
    assert "\n=1+1" not in csv


@pytest.mark.parametrize("body", [{"do": "upload", "name": "x.csv", "file": "not base64!"}, {"do": "upload", "name": "x.exe", "file": "aGk="}])
def test_bad_requests_are_refused_plainly(ask, body):
    assert isinstance(ask(expect=422, **body)["detail"], str)


def test_unknown_actions_do_nothing(ask):
    ask("delete_everything", expect=422)
