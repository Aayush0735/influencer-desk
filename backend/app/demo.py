"""The agents without a database, for the public demo on Vercel.

Each call runs the same agent code as the full platform, on simulated data, with the offline rules engine. Nothing is stored
and no key is needed: the visitor's browser keeps the campaign and passes in what an agent needs.
"""

import base64
import binascii
import json
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError

from app.agents.campaign_understanding import CampaignUnderstandingAgent
from app.agents.contact_verification import ContactVerificationAgent
from app.agents.discovery import InfluencerDiscoveryAgent
from app.agents.enrichment import ProfileEnrichmentAgent
from app.agents.evaluation import InfluencerEvaluationAgent, rescore
from app.agents.messaging import MessageGenerationAgent, problems
from app.agents.response_analysis import ResponseAnalysisAgent
from app.config import BACKEND_DIR
from app.integrations.errors import IntegrationError
from app.integrations.outreach import FACTORIES as OUTREACH
from app.integrations.outreach import SimulatedOutreachProvider
from app.models import Influencer
from app.providers.csv_provider import CSVDataProvider
from app.providers.meta_provider import MetaGraphAPIProvider
from app.providers.mock_provider import MockDataProvider
from app.providers.third_party import ThirdPartyProviderAdapter
from app.schemas.agents import CampaignRequirements, MessageSettings, ScoringWeights
from app.services.imports import FIELDS, ImportProblem, guess_mapping, parse_file, validate_rows
from app.services.reports import Report, to_csv, to_xlsx
from app.utils.handles import parse_handle, profile_url
from app.utils.security import mask
from app.utils.taxonomy import CITIES, CITY_ALIASES, COUNTRIES, COUNTRY_CODES, LANGUAGES, NICHES

SAMPLES = BACKEND_DIR.parent / "sample_data"
MAX_ROWS = 500

app = FastAPI(title="Influencer Desk demo", docs_url=None, redoc_url=None, openapi_url=None)


class Call(BaseModel):
    """One request shape for every action keeps the public surface small. Sizes are capped because anyone can call this."""

    do: Literal["brief", "discover", "enrich", "evaluate", "rescore", "messages", "check", "send", "replies", "upload", "validate", "handles", "export"]
    name: str = Field("Draft", max_length=200)
    text: str = Field("", max_length=10_000)
    file: str = Field("", max_length=1_400_000)  # base64
    filters: dict[str, Any] = {}
    requirements: dict[str, Any] = {}
    weights: dict[str, float] = {}
    settings: dict[str, Any] = {}
    voice: str | None = Field(None, max_length=1000)
    target: int = Field(200, ge=1, le=500)
    names: list[str] = Field([], max_length=MAX_ROWS)
    uploads: dict[str, dict] = Field({}, max_length=MAX_ROWS)
    items: list[dict[str, Any]] = Field([], max_length=200)
    columns: list[str] = Field([], max_length=60)
    rows: list[list[Any]] = Field([], max_length=2000)
    mapping: dict[str, str | None] = {}
    format: Literal["csv", "xlsx"] = "csv"


def start() -> dict:
    """What the dashboard needs before the first click."""
    return {
        "options": {
            "niches": list(NICHES),
            "countries": list(COUNTRIES),
            "languages": LANGUAGES,
            "cities": sorted(c for c in CITIES if c not in CITY_ALIASES),
            "city_country": CITIES,
        },
        "briefs": json.loads((SAMPLES / "sample_briefs.json").read_text(encoding="utf-8"))["briefs"],
        "influencers_csv": (SAMPLES / "sample_influencers.csv").read_text(encoding="utf-8"),
        "replies_csv": (SAMPLES / "sample_responses.csv").read_text(encoding="utf-8"),
        "integrations": {
            "ai": {"engine": "rules-v1", "live": False, "note": "The public demo uses the offline rules engine. The full version uses Claude when it has a key."},
            "data": [
                CSVDataProvider({}).status() | {"enabled": True, "note": "Values from the file you upload"},
                MockDataProvider().status() | {"enabled": True},
                MetaGraphAPIProvider().status() | {"enabled": False},
                ThirdPartyProviderAdapter().status() | {"enabled": False},
            ],
            "outreach": [f().status() | {"enabled": name == "simulated"} for name, f in OUTREACH.items()],
            "retention_days": 365,
            "follow_up_days": 4,
        },
    }


def _check(check, provenance: str, source: str) -> dict:
    return check.model_dump() | {"masked": mask(check.contact_type, check.value), "provenance": provenance, "source": source}


def brief(c: Call) -> dict:
    result = CampaignUnderstandingAgent().run(c.name, c.text, c.filters)
    return {"requirements": result.value.model_dump(), "engine": result.engine, "note": result.note}


def discover(c: Call) -> dict:
    out = InfluencerDiscoveryAgent().run(CampaignRequirements(**c.requirements), [CSVDataProvider(c.uploads), MockDataProvider()], c.target, set(c.names))
    return {"found": out.found, "duplicates": out.duplicates, "retries": out.retries, "pages": out.pages, "notes": out.notes, "errors": out.errors, "engine": out.engine}


def enrich(c: Call) -> dict:
    agent, checker = ProfileEnrichmentAgent(), ContactVerificationAgent()
    providers = [CSVDataProvider(c.uploads), MockDataProvider()]
    people = []
    for username in c.names[:50]:
        known = any(p.simulated and p.knows(username) for p in providers)
        base = {"username": username, "profile_url": profile_url(username), "is_simulated": known}
        try:
            merged, _ = agent.run(username, providers)
        except IntegrationError as exc:
            people.append(base | {"values": {}, "note": f"No profile data: {exc}", "verification_status": "unavailable", "retries": 0, "contacts": []})
            continue
        contacts = [
            _check(check(raw), "agency_supplied" if merged.sources[key] == "csv" else "publicly_listed", f"Profile via {merged.sources[key]}")
            for key, check in (("business_email", checker.email), ("business_phone", checker.phone))
            if (raw := merged.values.get(key))
        ]
        people.append(
            base
            | {
                "values": {k: v for k, v in merged.values.items() if not k.startswith("business_")},
                "sources": merged.sources,
                "providers": {p: sorted(k for k in v if not k.startswith("business_")) for p, v in merged.by_provider.items()},
                "references": merged.references,
                "verification_status": agent.verification_status(merged),
                "retries": merged.retries,
                "contacts": contacts,
                "note": None,
            }
        )
    return {"people": people}


def evaluate(c: Call) -> dict:
    agent, req, weights = InfluencerEvaluationAgent(), CampaignRequirements(**c.requirements), ScoringWeights(**c.weights)
    return {"results": [agent.run(p, req, weights).model_dump() for p in c.items[:50]]}


def rescore_all(c: Call) -> dict:
    weights = ScoringWeights(**c.weights)
    return {"results": [rescore(p["scores"], p["flags"], weights) for p in c.items]}


def messages(c: Call) -> dict:
    agent, req, settings = MessageGenerationAgent(), CampaignRequirements(**c.requirements), MessageSettings(**c.settings)
    return {"results": [[d.model_dump() for d in agent.run(p, req, settings, c.voice)] for p in c.items[:50]]}


def check(c: Call) -> dict:
    return {"problems": problems(c.text, MessageSettings(**c.settings))}


def send(c: Call) -> dict:
    """Simulated sending only. A real person always comes back as 'manual', exactly as in the full version."""
    provider, results = SimulatedOutreachProvider(), []
    for item in c.items:
        person = Influencer(username=str(item["username"]), is_simulated=MockDataProvider().knows(str(item["username"])))
        verdict = provider.check(person)
        if not verdict.allowed:
            results.append({"status": "manual_required", "detail": verdict.reason})
            continue
        try:
            provider.send(person, str(item.get("body", "")), int(item["attempt"]))
            results.append({"status": "sent", "provider": provider.name})
        except IntegrationError as exc:
            results.append({"status": "failed", "error": str(exc), "provider": provider.name})
    return {"results": results}


def replies(c: Call) -> dict:
    agent, checker, results = ResponseAnalysisAgent(), ContactVerificationAgent(), []
    for item in c.items:
        text, region = str(item.get("text", ""))[:5000], COUNTRY_CODES.get(item.get("country") or "")
        found = agent.run(text, region)
        checks = [checker.phone(p, region) for p in found.phone_numbers] + [checker.email(e) for e in found.emails]
        review = found.requires_human_review or any(k.validation_status != "valid_format" for k in checks)
        results.append(
            {
                "category": found.response_category,
                "summary": found.summary,
                "engine": found.engine,
                "requires_human_review": review,
                "contacts": [_check(k, "provided", "Reply") for k in checks],
            }
        )
    return {"results": results}


def upload(c: Call) -> dict:
    try:
        content = base64.b64decode(c.file, validate=True)
    except binascii.Error as exc:
        raise HTTPException(422, "The file could not be read.") from exc
    columns, rows = parse_file(c.name, content)
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, f"The public demo reads up to {MAX_ROWS} rows. The full version reads 10,000.")
    return {"columns": columns, "rows": rows, "mapping": guess_mapping(columns), "fields": FIELDS}


def validate(c: Call) -> dict:
    return validate_rows(c.columns, [[str(v) for v in r] for r in c.rows], c.mapping)


def handles(c: Call) -> dict:
    return {"results": [dict(zip(("handle", "problem"), parse_handle(n), strict=True)) for n in c.names]}


def export(c: Call) -> dict:
    report = Report(c.name, c.columns, c.rows)
    return {"content": base64.b64encode(to_csv(report) if c.format == "csv" else to_xlsx(report, c.text)).decode()}


ACTIONS = {
    "brief": brief,
    "discover": discover,
    "enrich": enrich,
    "evaluate": evaluate,
    "rescore": rescore_all,
    "messages": messages,
    "check": check,
    "send": send,
    "replies": replies,
    "upload": upload,
    "validate": validate,
    "handles": handles,
    "export": export,
}


# One address, whatever path the host forwards.
@app.get("/{path:path}")
def get(path: str) -> dict:
    return start()


@app.post("/{path:path}")
def post(path: str, call: Call) -> dict:
    try:
        return ACTIONS[call.do](call)
    except ImportProblem as exc:
        raise HTTPException(422, str(exc)) from exc
    except (ValidationError, KeyError, TypeError) as exc:
        raise HTTPException(422, "The request is not valid.") from exc
