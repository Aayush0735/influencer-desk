"""Agent 9 (reporting half): report tables and their CSV and Excel exports."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Campaign, ContactDetail, InfluencerResponse, OutreachMessage
from app.models import CampaignInfluencer as CI
from app.services import metrics
from app.utils.security import decrypt, mask
from app.utils.time import utcnow

REPORTS = {
    "influencers": "Campaign influencers",
    "discovery": "Discovery",
    "outreach": "Outreach",
    "contacts": "Contact collection",
    "responses": "Response analysis",
    "conversion": "Conversion",
}
UNAVAILABLE = "Unavailable"


@dataclass
class Report:
    title: str
    columns: list[str]
    rows: list[list]


def build(db: Session, kind: str, campaign_ids: list[int] | None, reveal_contacts: bool = False) -> Report:
    people = select(CI).options(selectinload(CI.influencer), selectinload(CI.campaign)).order_by(CI.campaign_id, CI.rank.nulls_last(), CI.id)
    if campaign_ids is not None:
        people = people.where(CI.campaign_id.in_(campaign_ids))

    def known(value):
        return UNAVAILABLE if value in (None, "", []) else ", ".join(value) if isinstance(value, list) else value

    title = REPORTS[kind]
    if kind == "influencers":
        columns = [
            "Campaign",
            "Username",
            "Profile URL",
            "Niche",
            "City",
            "Country",
            "Followers",
            "Engagement %",
            "Score",
            "Confidence %",
            "Recommendation",
            "Reason",
            "Missing data",
            "Flags",
            "Stage",
            "Simulated",
        ]
        rows = [
            [
                c.campaign.name,
                i.username,
                i.profile_url,
                known(i.niche),
                known(i.city),
                known(i.country),
                known(i.followers),
                known(i.engagement_rate),
                known(c.overall_score),
                known(c.confidence),
                known(c.recommendation),
                c.reason or "",
                ", ".join(c.missing_fields),
                "; ".join(c.flags),
                c.stage,
                yes(i.is_simulated),
            ]
            for c in db.scalars(people)
            if (i := c.influencer)
        ]
    elif kind == "discovery":
        columns = [
            "Campaign",
            "Rank",
            "Username",
            "Source",
            "Retrieved at (UTC)",
            "Followers",
            "Engagement %",
            "Niche",
            "Country",
            "Score",
            "Recommendation",
            "Proposed",
            "Shortlisted",
            "Simulated",
        ]
        rows = [
            [
                c.campaign.name,
                c.rank or "",
                i.username,
                i.source,
                stamp(i.data_retrieved_at),
                known(i.followers),
                known(i.engagement_rate),
                known(i.niche),
                known(i.country),
                known(c.overall_score),
                known(c.recommendation),
                yes(c.suggested),
                "Undecided" if c.shortlisted is None else yes(c.shortlisted),
                yes(i.is_simulated),
            ]
            for c in db.scalars(people.where(CI.origin == "discovery"))
            if (i := c.influencer)
        ]
    elif kind == "outreach":
        columns = [
            "Campaign",
            "Username",
            "Status",
            "Message",
            "Written by",
            "Approved at (UTC)",
            "Channel",
            "Sent at (UTC)",
            "Attempts",
            "Next follow-up (UTC)",
            "Error",
            "Simulated",
        ]
        query = select(OutreachMessage).join(CI).where(OutreachMessage.selected).order_by(CI.campaign_id, OutreachMessage.id)
        rows = [
            [
                m.campaign_influencer.campaign.name,
                m.campaign_influencer.influencer.username,
                m.status,
                m.body,
                m.engine,
                stamp(m.approved_at),
                m.provider or "",
                stamp(m.sent_at),
                m.attempts,
                stamp(m.next_follow_up_at),
                m.error or "",
                yes(m.campaign_influencer.influencer.is_simulated),
            ]
            for m in db.scalars(scoped(query, campaign_ids))
        ]
    elif kind == "contacts":
        columns = ["Username", "Type", "Value", "Origin", "Source", "Format check", "Confirmed by a person", "Flags", "Recorded at (UTC)", "Simulated"]
        query = select(ContactDetail).options(selectinload(ContactDetail.influencer)).order_by(ContactDetail.id)
        if campaign_ids is not None:
            query = query.where(ContactDetail.campaign_id.in_(campaign_ids))
        rows = []
        for c in db.scalars(query):
            value = decrypt(c.value_encrypted)
            rows.append(
                [
                    c.influencer.username,
                    c.contact_type,
                    value if reveal_contacts else mask(c.contact_type, value),
                    c.provenance.replace("_", " "),
                    c.source,
                    c.validation_status.replace("_", " "),
                    yes(c.verified_at),
                    "; ".join(c.flags),
                    stamp(c.created_at),
                    yes(c.influencer.is_simulated),
                ]
            )
    elif kind == "responses":
        columns = ["Campaign", "Username", "Received at (UTC)", "Category", "Summary", "Reply", "Needs review", "Classified by", "Source", "Simulated"]
        query = select(InfluencerResponse).join(CI).order_by(CI.campaign_id, InfluencerResponse.id)
        rows = [
            [
                r.campaign_influencer.campaign.name,
                r.campaign_influencer.influencer.username,
                stamp(r.received_at),
                r.category or "Not processed",
                r.summary or "",
                r.body if r.body is not None else "Removed by retention policy",
                yes(r.requires_human_review),
                r.engine or "",
                r.source,
                yes(r.is_simulated),
            ]
            for r in db.scalars(scoped(query, campaign_ids))
        ]
    else:
        columns = [
            "Campaign",
            "In campaign",
            "Analysed",
            "Shortlisted",
            "Approved",
            "Sent",
            "Replied",
            "Response rate %",
            "Positive replies",
            "Phones shared",
            "Emails shared",
            "Opted out",
            "Awaiting reply",
        ]
        query = select(Campaign).order_by(Campaign.name)
        if campaign_ids is not None:
            query = query.where(Campaign.id.in_(campaign_ids))
        rows = []
        for campaign in db.scalars(query):
            f = metrics.funnel(db, [campaign.id])
            rows.append(
                [
                    campaign.name,
                    f["in_campaigns"],
                    f["analysed"],
                    f["shortlisted"],
                    f["messages_approved"],
                    f["messages_sent"],
                    f["responses"],
                    "" if f["response_rate"] is None else f["response_rate"],
                    f["positive_responses"],
                    f["phones_collected"],
                    f["emails_collected"],
                    f["opted_out"],
                    f["pending_responses"],
                ]
            )
    return Report(title, columns, rows)


def scoped(query, campaign_ids):
    return query if campaign_ids is None else query.where(CI.campaign_id.in_(campaign_ids))


def yes(value) -> str:
    return "Yes" if value else "No"


def stamp(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else ""


def safe(value):
    """Stop spreadsheet programs from running outside text as a formula."""
    if isinstance(value, str) and value[:1] in "=+-@\t\r" and not re.fullmatch(r"\+?[\d•]+", value):
        return "'" + value
    return value


def to_csv(report: Report) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(report.columns)
    writer.writerows([safe(v) for v in row] for row in report.rows)
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(report: Report, scope: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = report.title[:31]
    sheet.append(report.columns)
    for row in report.rows:
        sheet.append([safe(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)) if isinstance(v, str) else v for v in row])
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A34")
    for n, name in enumerate(report.columns, start=1):
        longest = max([len(name), *(len(str(row[n - 1])) for row in report.rows[:200])])
        sheet.column_dimensions[get_column_letter(n)].width = min(max(longest + 2, 10), 60)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    about = book.create_sheet("About")
    for line in (
        ["Report", report.title],
        ["Scope", safe(scope)],
        ["Generated (UTC)", stamp(utcnow())],
        ["Rows", len(report.rows)],
        ["Unavailable", "No data source supplied this value. It is not zero."],
        ["Simulated", "Rows marked Yes are fictional demo data."],
    ):
        about.append(line)
    about.column_dimensions["A"].width, about.column_dimensions["B"].width = 18, 70
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
