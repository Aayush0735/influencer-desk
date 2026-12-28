"""A 500-row list has to go through the whole workflow quickly, with every request staying responsive."""

import io
import random
import time


def test_500_records_end_to_end(manager):
    pick = random.Random(7)
    rows = ["Username,Followers,Engagement Rate,Niche,Country"] + [
        f"scale.person{i},{pick.randint(5_000, 250_000)},{pick.uniform(0.5, 9):.2f},{pick.choice(['Fashion', 'Lifestyle', 'Beauty'])},India" for i in range(500)
    ]
    campaign = manager.campaign("Scale")
    upload = manager.call("POST", "/uploads", files={"file": ("big.csv", io.BytesIO("\n".join(rows).encode()))})
    marks, start = {}, time.perf_counter()

    def lap(name):
        nonlocal start
        marks[name], start = round(time.perf_counter() - start, 2), time.perf_counter()

    run = manager.post(f"/campaigns/{campaign}/process-upload", {"upload_id": upload["id"], "mapping": upload["mapping"]})["execution_id"]
    manager.wait(run, "waiting_message_approval", timeout=90)
    lap("import, enrich, score, write")
    for path in ("/influencers", "/messages", "/dashboard"):
        page = manager.get(path, campaign_id=campaign)
        lap(path)
    assert page["funnel"]["analysed"] == 500
    while pending := manager.get("/messages", campaign_id=campaign, status="pending_approval", page_size=200)["items"]:
        assert not manager.post("/messages/bulk", {"ids": [m["id"] for m in pending], "action": "approve"})["problems"]
    lap("approve")
    manager.post(f"/executions/{run}/start-outreach")
    manager.wait(run, "waiting_responses", timeout=90)
    lap("outreach")
    assert manager.get("/messages", campaign_id=campaign)["counts"] == {"manual_required": 500}  # real people are never messaged automatically
    assert manager.get("/reports/influencers", campaign_id=campaign, format="xlsx").content[:2] == b"PK"
    lap("Excel report")
    print("\nseconds:", marks)
    assert sum(marks.values()) < 60 and max(marks["/influencers"], marks["/messages"], marks["/dashboard"]) < 1
