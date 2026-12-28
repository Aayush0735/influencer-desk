"""Agent 3: builds the structured profile from whatever the providers legitimately know."""

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from app.providers.base import InfluencerDataProvider
from app.providers.registry import MergedProfile, lookup
from app.services import llm
from app.utils.taxonomy import NICHES, country_of, find_city, find_country, find_niches, normalise_country
from app.utils.untrusted import GUARD, wrap

PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You label Instagram creators by niche from their bio and captions. Choose up to three from: {niches}. "
            "Return an empty list when the text does not show a niche.\n" + GUARD,
        ),
        ("human", "{text}"),
    ]
)


class NicheLabels(BaseModel):
    niches: list[str] = Field(description="Up to three niches, most prominent first")


class ProfileEnrichmentAgent:
    name = "Profile Enrichment Agent"

    def run(self, username: str, providers: list[InfluencerDataProvider]) -> tuple[MergedProfile, str]:
        """Returns the merged profile and the engine used. Raises an IntegrationError when nobody has data."""
        merged, engine = lookup(username, providers), llm.RULES_ENGINE
        values, sources = merged.values, merged.sources
        text = "\n".join([values.get("bio") or "", *values.get("captions", [])]).strip()
        if not values.get("niche") and text:
            result = llm.run(NicheLabels, PROMPT, {"niches": ", ".join(NICHES), "text": wrap(text)}, lambda: NicheLabels(niches=find_niches(text)[:3]))
            labels = [n for n in result.value.niches if n in NICHES][:3]
            if labels:
                values["niche"], sources["niche"], engine = labels, "inferred_from_content", result.engine
        if not values.get("city") and values.get("bio") and (city := find_city(values["bio"])):
            values["city"], sources["city"] = city, "inferred_from_bio"
        if values.get("country"):
            values["country"] = normalise_country(values["country"])
        elif values.get("city") and (country := country_of(values["city"])):
            values["country"], sources["country"] = country, "inferred_from_city"
        elif values.get("bio") and (country := find_country(values["bio"])):
            values["country"], sources["country"] = country, "inferred_from_bio"
        return merged, engine

    @staticmethod
    def verification_status(merged: MergedProfile) -> str:
        if merged.simulated:
            return "simulated"
        return "provider_confirmed" if set(merged.by_provider) - {"csv"} else "agency_supplied"
