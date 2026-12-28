"""Agent 1: turns a client's brief into structured search criteria."""

import re

from langchain_core.prompts import ChatPromptTemplate

from app.schemas.agents import BriefExtraction, CampaignRequirements
from app.services import llm
from app.utils.taxonomy import COUNTRY_CODES, NICHES, find_city, find_country, find_languages, find_niches
from app.utils.untrusted import GUARD, wrap

PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You convert influencer-marketing briefs into search criteria for an agency. Record only what the brief states. "
            "Use null or an empty list for anything it does not state; the team is asked about gaps separately.\n"
            "Prefer these niche names when they fit: {niches}.\n"
            "Write follower counts as whole numbers: 20k is 20000 and 1 lakh is 100000. Write countries by their full English "
            "name.\n" + GUARD,
        ),
        ("human", "Campaign: {name}\n\nBrief:\n{brief}"),
    ]
)

NUM = r"(\d[\d,]*(?:\.\d+)?)\s*(k|m|lakhs?|l|million|thousand)?\b"
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "l": 1e5, "lakh": 1e5, "lakhs": 1e5}
CURRENCY = {"inr": "INR", "rs": "INR", "₹": "INR", "rupees": "INR", "$": "USD", "usd": "USD", "aed": "AED", "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR"}
OBJECTIVES = {
    "Brand Awareness": ["awareness", "visibility", "reach"],
    "Sales": ["sales", "conversion", "purchase", "revenue"],
    "Product Launch": ["launch", "launching"],
    "Engagement": ["community", "engagement campaign"],
    "User-generated Content": ["ugc", "user-generated"],
    "App Installs": ["app install", "downloads"],
}
COLLABS = {"barter": "Barter", "paid": "Paid partnership", "affiliate": "Affiliate", "ambassador": "Brand ambassador", "gifting": "Gifting"}


def _value(number: str, unit: str | None) -> int:
    return round(float(number.replace(",", "")) * SCALE.get((unit or "").lower(), 1))


def followers_from(text: str) -> tuple[int | None, int | None]:
    low = text.lower().replace("–", "-").replace("—", "-")
    m = re.search(rf"{NUM}\s*(?:-|to|and)\s*{NUM}\s*(?:instagram\s+)?followers", low)
    if m:
        a, b = _value(m[1], m[2] or m[4]), _value(m[3], m[4])
        return (a, b) if a <= b else (_value(m[1], m[2]), b)
    m = re.search(rf"(?:min(?:imum)?(?:\s+of)?|at least|over|above|more than)\s+{NUM}\s*followers", low) or re.search(rf"{NUM}\s*\+\s*followers", low)
    if m:
        return _value(m[1], m[2]), None
    m = re.search(rf"(?:max(?:imum)?(?:\s+of)?|up to|under|below|less than)\s+{NUM}\s*followers", low)
    if m:
        return None, _value(m[1], m[2])
    return None, None


def engagement_from(text: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)(?=[^.]{0,30}engagement)|engagement[^.%]{0,40}?(\d+(?:\.\d+)?)\s*(?:%|percent)", text, re.I)
    return float(m[1] or m[2]) if m else None


def budget_from(text: str) -> tuple[int | None, int | None, str | None]:
    low = text.lower().replace("–", "-")
    m = re.search(r"(?:budget|fee|pay|per creator|per influencer)[^.]*", low)
    if not m:
        return None, None, None
    part = m[0]
    currency = next((code for sign, code in CURRENCY.items() if re.search(rf"(?<![a-z]){re.escape(sign)}(?![a-z])", part)), None)
    values = [_value(a, b) for a, b in re.findall(NUM, part)]
    if len(values) >= 2:
        return min(values[:2]), max(values[:2]), currency
    return (None, values[0], currency) if values else (None, None, None)


def rules(brief: str) -> BriefExtraction:
    low = brief.lower()
    min_f, max_f = followers_from(brief)
    b_min, b_max, currency = budget_from(brief)
    country = find_country(brief)
    return BriefExtraction(
        niche=find_niches(brief),
        keywords=[],
        country=country,
        city=find_city(brief),
        min_followers=min_f,
        max_followers=max_f,
        minimum_engagement_rate=engagement_from(brief),
        language=find_languages(brief),
        audience_country=country if re.search(r"audience", low) else None,
        budget_min=b_min,
        budget_max=b_max,
        budget_currency=currency,
        collaboration_type=next((v for k, v in COLLABS.items() if re.search(rf"\b{k}\b", low)), None),
        objective=next((name for name, words in OBJECTIVES.items() if any(w in low for w in words)), None),
    )


QUESTIONS = {
    "niche": "Which type of creator should we look for (for example fashion, travel or food)?",
    "country": "Which country should the influencers be based in?",
}
OPTIONAL = {
    "min_followers": "minimum followers",
    "max_followers": "maximum followers",
    "minimum_engagement_rate": "engagement rate",
    "language": "language",
    "objective": "objective",
    "budget_max": "budget",
}


class CampaignUnderstandingAgent:
    name = "Campaign Understanding Agent"

    def run(self, campaign_name: str, brief: str, form: dict | None = None) -> llm.EngineResult[CampaignRequirements]:
        """`form` holds filters chosen in the UI. They override whatever the brief says."""
        result = llm.run(BriefExtraction, PROMPT, {"name": campaign_name, "brief": wrap(brief), "niches": ", ".join(NICHES)}, lambda: rules(brief))
        data = result.value.model_dump()
        data["niche"] = list(dict.fromkeys((find_niches(n) or [n.strip().title()])[0] for n in data["niche"] if n.strip()))
        data |= {k: v for k, v in (form or {}).items() if k in BriefExtraction.model_fields and v not in (None, "", [])}
        for key in ("min_followers", "max_followers", "budget_min", "budget_max", "minimum_engagement_rate"):
            if data.get(key) is not None and data[key] < 0:
                data[key] = None
        req = CampaignRequirements(campaign_name=campaign_name, **data)
        req.missing_required = [f for f in QUESTIONS if not getattr(req, f)]
        req.questions = [QUESTIONS[f] for f in req.missing_required]
        req.missing_optional = [label for f, label in OPTIONAL.items() if not getattr(req, f)]
        if re.search(r"(good|high|strong)\s+engagement", brief, re.I) and req.minimum_engagement_rate is None:
            req.notes.append("'Good engagement' has no number in the brief, so engagement is judged against typical rates for each follower tier.")
        if req.country and req.country not in COUNTRY_CODES:
            req.notes.append(f"No phone-number region is set up for {req.country}; numbers need a country code to be validated.")
        result.value = req
        return result
