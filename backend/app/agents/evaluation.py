"""Agent 4: transparent scoring out of 100.

Each component yields a share of its weight between 0 and 1, or None when the data is unavailable. Unavailable
components leave the calculation: the score is the points earned divided by the points that could be judged. The
confidence figure says how much of the total weight could be judged. Below half, there is no score.
"""

from langchain_core.prompts import ChatPromptTemplate

from app.schemas.agents import CampaignRequirements, ComponentScore, ContentAssessment, Evaluation, ScoringWeights
from app.services import llm
from app.utils.taxonomy import RELATED, find_niches
from app.utils.untrusted import GUARD, looks_like_injection, wrap

PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You assess whether a creator's content suits a brand campaign. Rate content quality and brand suitability from 0 to "
            "10, using only the text given: 5 is ordinary and on topic, 8 or more needs clear, specific evidence. List only "
            "brand-safety concerns that the text itself shows.\n" + GUARD,
        ),
        ("human", "Campaign niches: {niches}\nObjective: {objective}\nTopics: {keywords}\n\nCreator profile text:\n{text}"),
    ]
)
# (followers up to, typical engagement rate in percent). Internal rules of thumb; see docs/architecture.md.
TIERS = [(10_000, 4.0), (50_000, 2.8), (100_000, 2.3), (500_000, 1.8), (float("inf"), 1.3)]


MIN_JUDGED = 50  # points of evidence needed before a score means anything


def overall_score(earned: float, judged: float) -> float | None:
    return round(earned / judged * 100, 1) if judged >= MIN_JUDGED else None


def rescore(scores: dict, flags: list[str], weights: ScoringWeights) -> dict:
    """Apply new weights to an existing evaluation. Arithmetic only, so no AI calls."""
    limits, prefix, parts, earned, judged = weights.model_dump(), "Outside the brief: ", {}, 0.0, 0.0
    for key, part in scores.items():
        share = part.get("share")
        points = None if share is None else round(share * limits[key], 1)
        parts[key] = {**part, "points": points, "max_points": limits[key]}
        if points is not None:
            earned, judged = earned + points, judged + limits[key]
    overall = overall_score(earned, judged)
    recommendation = InfluencerEvaluationAgent._recommend(overall, [f for f in flags if not f.startswith(prefix)], [f for f in flags if f.startswith(prefix)])
    return {"scores": parts, "score": overall, "confidence": round(judged, 1), "recommendation": recommendation}


def typical_rate(followers: int) -> float:
    return next(rate for limit, rate in TIERS if followers <= limit)


def score_niche(p: dict, req: CampaignRequirements) -> tuple[float | None, str]:
    if not req.niche:
        return None, "The campaign has no niche to compare with"
    theirs = p.get("niche") or []
    if not theirs:
        return None, "Niche unavailable"
    exact = [n for n in req.niche if n in theirs]
    if exact:
        focus = 1.0 if theirs[0] in req.niche else 0.88
        breadth = 0.9 + 0.1 * len(exact) / len(req.niche)
        return round(focus * breadth, 3), f"Creates {' and '.join(exact)} content"
    near = [n for n in theirs if any(n in RELATED.get(want, set()) for want in req.niche)]
    if near:
        return 0.45, f"{near[0]} is related to the campaign niche, but not a direct match"
    return 0.05, f"{', '.join(theirs)} does not match {', '.join(req.niche)}"


def score_engagement(p: dict, req: CampaignRequirements) -> tuple[float | None, str]:
    rate, followers = p.get("engagement_rate"), p.get("followers")
    if rate is None:
        return None, "Engagement rate unavailable"
    if req.minimum_engagement_rate:
        target, basis = req.minimum_engagement_rate, f"the {req.minimum_engagement_rate:g}% minimum"
    elif followers:
        target = typical_rate(followers)
        basis = f"about {target:g}% typical at this size"
    else:
        target, basis = 2.5, "a general 2.5% reference"
    ratio = rate / target
    # Meeting the target earns 75% of the points; 1.6 times the target earns all of them.
    share = 0.75 * ratio if ratio < 1 else min(1.0, 0.75 + 0.25 * (ratio - 1) / 0.6)
    return round(max(share, 0), 3), f"{rate:g}% engagement against {basis}"


def score_location(p: dict, req: CampaignRequirements) -> tuple[float | None, str]:
    want = req.audience_country or req.country
    if not want:
        return None, "The campaign has no target location"
    audience = p.get("audience") or {}
    if audience.get("top_country") and audience.get("top_country_share") is not None:
        share = audience["top_country_share"]
        if audience["top_country"] == want:
            return round(min(1.0, 0.4 + share / 100 * 0.75), 3), f"{share:g}% of the audience is in {want}"
        return round(max(0.0, (100 - share) / 100 * 0.3), 3), f"The audience is mostly in {audience['top_country']}"
    if p.get("country"):
        if p["country"] == want:
            in_city = not req.city or (p.get("city") or "").lower() == req.city.lower()
            return (0.75 if in_city else 0.6), f"Based in {p['country']}; audience data is unavailable, so points are capped"
        return 0.1, f"Based in {p['country']}, not {want}; audience data unavailable"
    return None, "Location and audience data unavailable"


def score_followers(p: dict, req: CampaignRequirements) -> tuple[float | None, str]:
    n, low, high = p.get("followers"), req.min_followers, req.max_followers
    if n is None:
        return None, "Follower count unavailable"
    if low is None and high is None:
        return None, "The campaign has no follower range"
    if (low is None or n >= low) and (high is None or n <= high):
        return 1.0, f"{n:,} followers is inside the requested range"
    edge = low if low is not None and n < low else high
    distance = abs(n - edge) / max(edge, 1)
    return round(max(0.0, 0.7 - distance), 3), f"{n:,} followers is outside the requested range"


def content_rules(p: dict, req: CampaignRequirements) -> ContentAssessment:
    text = " ".join([p.get("bio") or "", *(p.get("captions") or [])])
    on_topic = bool(set(find_niches(text)) & set(req.niche)) if req.niche else True
    keywords = sum(k.lower() in text.lower() for k in req.keywords)
    score = 5.5 + (2 if on_topic else 0) + min(keywords, 2) * 0.75 + (1 if len(p.get("captions") or []) >= 3 else 0)
    return ContentAssessment(
        content_quality=min(score, 10),
        brand_concerns=[],
        explanation="Captions and bio match the campaign topics" if on_topic else "Captions and bio show little overlap with the campaign topics",
    )


def metric_flags(p: dict) -> list[str]:
    flags = []
    rate, followers, following, posts = (p.get(k) for k in ("engagement_rate", "followers", "following", "posts_count"))
    if rate is not None and followers:
        typical = typical_rate(followers)
        if rate > max(15, typical * 5):
            flags.append(f"Engagement of {rate:g}% is unusually high for {followers:,} followers")
        elif followers >= 20_000 and rate < typical * 0.2:
            flags.append(f"Engagement of {rate:g}% is unusually low for {followers:,} followers; check for inactive or bought followers")
    if following and followers and following > 5_000 and following > followers * 0.05:
        flags.append(f"Follows {following:,} accounts, a common follow-for-follow pattern")
    if followers and posts is not None and followers >= 20_000 and posts < 15:
        flags.append(f"{followers:,} followers with only {posts} posts")
    return flags


def filter_failures(p: dict, req: CampaignRequirements) -> list[str]:
    """Campaign limits this profile is known to break. Missing values never count as a failure."""
    out, n, rate = [], p.get("followers"), p.get("engagement_rate")
    if n is not None and req.min_followers is not None and n < req.min_followers:
        out.append(f"Below {req.min_followers:,} followers")
    if n is not None and req.max_followers is not None and n > req.max_followers:
        out.append(f"Above {req.max_followers:,} followers")
    if rate is not None and req.minimum_engagement_rate and rate < req.minimum_engagement_rate:
        out.append(f"Engagement below {req.minimum_engagement_rate:g}%")
    if p.get("country") and req.country and p["country"] != req.country:
        out.append(f"Based in {p['country']}")
    if p.get("city") and req.city and p["city"].lower() != req.city.lower():
        out.append(f"Based in {p['city']}, not {req.city}")
    if p.get("languages") and req.language and not set(p["languages"]) & set(req.language):
        out.append(f"Does not post in {' or '.join(req.language)}")
    return out


def price_flag(p: dict, req: CampaignRequirements) -> list[str]:
    """A listed rate is an opening price, so one above the budget asks for a person's decision instead of ruling anyone out."""
    if p.get("rate_min") and req.budget_max and p.get("rate_currency") == req.budget_currency and p["rate_min"] > req.budget_max:
        return [f"Listed rate starts at {p['rate_min']:,} {p['rate_currency']}, above the budget of {req.budget_max:,}"]
    return []


FIELD_LABELS = {
    "followers": "Follower count",
    "engagement_rate": "Engagement rate",
    "audience": "Audience demographics",
    "niche": "Niche",
    "country": "Location",
    "bio": "Bio",
    "languages": "Languages",
}


class InfluencerEvaluationAgent:
    name = "Influencer Evaluation Agent"

    def run(self, profile: dict, req: CampaignRequirements, weights: ScoringWeights) -> Evaluation:
        shares = {
            "niche": score_niche(profile, req),
            "engagement": score_engagement(profile, req),
            "location": score_location(profile, req),
            "followers": score_followers(profile, req),
        }
        flags, engine, note = metric_flags(profile), llm.RULES_ENGINE, None
        text = "\n".join([profile.get("bio") or "", *(profile.get("captions") or [])]).strip()
        if text:
            result = llm.run(
                ContentAssessment,
                PROMPT,
                {
                    "niches": ", ".join(req.niche) or "not specified",
                    "objective": req.objective or "not specified",
                    "keywords": ", ".join(req.keywords) or "not specified",
                    "text": wrap(text),
                },
                lambda: content_rules(profile, req),
            )
            engine, note = result.engine, result.note
            shares["content"] = (max(0, min(result.value.content_quality, 10)) / 10, result.value.explanation[:300])
            flags += [f"Brand concern: {c[:150]}" for c in result.value.brand_concerns[:3]]
        else:
            shares["content"] = (None, "No bio or captions available")
        if looks_like_injection(text):
            flags.append("Profile text tries to give instructions to AI tools; it was ignored")

        limits, components, earned, judged = weights.model_dump(), {}, 0.0, 0.0
        for key, (share, why) in shares.items():
            limit = limits[key]
            points = None if share is None else round(share * limit, 1)
            components[key] = ComponentScore(points=points, max_points=limit, explanation=why, share=share)
            if points is not None:
                earned += points
                judged += limit
        overall = overall_score(earned, judged)
        failures = filter_failures(profile, req)
        flags += price_flag(profile, req)
        missing = [label for key, label in FIELD_LABELS.items() if profile.get(key) in (None, "", [], {})]
        recommendation = self._recommend(overall, flags, failures)
        return Evaluation(
            overall_score=overall,
            confidence=round(judged, 1),
            components=components,
            recommendation=recommendation,
            reason=self._reason(components, failures, flags),
            missing_fields=missing,
            flags=flags,
            filter_failures=failures,
            engine=engine,
            note=note,
        )

    @staticmethod
    def _recommend(overall: float | None, flags: list[str], failures: list[str]) -> str:
        if overall is None:
            return "Insufficient Data"
        if failures:
            return "Outside Requirements"
        if overall < 50:
            return "Not Recommended"
        if flags:
            return "Review Needed"
        return "Highly Recommended" if overall >= 80 else "Recommended" if overall >= 65 else "Consider"

    @staticmethod
    def _reason(components: dict[str, ComponentScore], failures: list[str], flags: list[str]) -> str:
        known = [c for c in components.values() if c.points is not None and c.max_points]
        known.sort(key=lambda c: (c.points / c.max_points, c.max_points))
        parts = []
        if known:
            parts.append(f"Strongest: {known[-1].explanation}.")
            if len(known) > 1 and known[0].points / known[0].max_points < 0.7:
                parts.append(f"Weakest: {known[0].explanation}.")
        if failures:
            parts.append(f"Outside the brief: {'; '.join(failures)}.")
        if flags:
            parts.append(f"Check: {flags[0]}.")
        return " ".join(parts) or "Not enough data to judge this profile."
