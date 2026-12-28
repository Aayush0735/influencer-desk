"""Typed inputs and outputs of the agents."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ResponseCategory

NullStr = str | None


class BriefExtraction(BaseModel):
    """What the brief says. Unknown values stay null."""

    niche: list[str] = Field(description="Influencer niches the brief asks for")
    keywords: list[str] = Field(description="Specific topics or styles named in the brief")
    country: NullStr = Field(description="Country the influencers should be based in")
    city: NullStr
    min_followers: int | None
    max_followers: int | None
    minimum_engagement_rate: float | None = Field(description="Percent. Null if the brief only says 'good engagement'")
    language: list[str]
    audience_country: NullStr
    budget_min: int | None = Field(description="Lowest fee per creator")
    budget_max: int | None = Field(description="Highest fee per creator")
    budget_currency: NullStr = Field(description="ISO 4217 code")
    collaboration_type: NullStr
    objective: NullStr


class CampaignRequirements(BriefExtraction):
    campaign_name: str = ""
    platform: str = "Instagram"
    niche: list[str] = []
    keywords: list[str] = []
    country: NullStr = None
    city: NullStr = None
    min_followers: int | None = Field(None, ge=0)
    max_followers: int | None = Field(None, ge=0)
    minimum_engagement_rate: float | None = Field(None, ge=0, le=100)
    language: list[str] = []
    audience_country: NullStr = None
    budget_min: int | None = Field(None, ge=0)
    budget_max: int | None = Field(None, ge=0)
    budget_currency: NullStr = None
    collaboration_type: NullStr = None
    objective: NullStr = None
    missing_required: list[str] = []
    missing_optional: list[str] = []
    questions: list[str] = []
    notes: list[str] = []

    @model_validator(mode="after")
    def order_ranges(self):
        for low, high in (("min_followers", "max_followers"), ("budget_min", "budget_max")):
            a, b = getattr(self, low), getattr(self, high)
            if a is not None and b is not None and a > b:
                setattr(self, low, b)
                setattr(self, high, a)
        return self


class ScoringWeights(BaseModel):
    niche: float = Field(30, ge=0, le=100)
    engagement: float = Field(25, ge=0, le=100)
    location: float = Field(20, ge=0, le=100)
    followers: float = Field(15, ge=0, le=100)
    content: float = Field(10, ge=0, le=100)

    @model_validator(mode="after")
    def total_100(self):
        if abs(sum(self.model_dump().values()) - 100) > 0.01:
            raise ValueError("Scoring weights must add up to 100")
        return self


class ContentAssessment(BaseModel):
    """Claude's only influence on the score. Everything else is arithmetic."""

    content_quality: float = Field(description="0 to 10: fit and quality of the content for this campaign")
    brand_concerns: list[str] = Field(description="Specific brand-safety concerns seen in the text. Empty if none")
    explanation: str = Field(description="One sentence")


class ComponentScore(BaseModel):
    points: float | None
    max_points: float
    explanation: str
    share: float | None = None  # 0 to 1, independent of the weight, so weights can change later without loss


class Evaluation(BaseModel):
    overall_score: float | None
    confidence: float
    components: dict[str, ComponentScore]
    recommendation: str
    reason: str
    missing_fields: list[str]
    flags: list[str]
    filter_failures: list[str]
    engine: str
    note: NullStr = None


class MessageSettings(BaseModel):
    brand_name: str = Field("", max_length=120)
    sender_name: str = Field("", max_length=120)
    tone: Literal["formal", "casual"] = "casual"
    language: str = Field("English", max_length=30)
    length: Literal["short", "medium", "long"] = "medium"
    collaboration_type: str = Field("collaboration", max_length=120)
    campaign_details: str = Field("", max_length=1000)
    variations: int = Field(2, ge=1, le=3)


class MessageDrafts(BaseModel):
    messages: list[str]


class Draft(BaseModel):
    body: str
    engine: str
    warnings: list[str] = []


class ResponseExtraction(BaseModel):
    response_category: ResponseCategory
    phone_numbers: list[str] = Field(description="Exactly as written in the message")
    emails: list[str] = Field(description="Exactly as written in the message")
    requires_human_review: bool
    summary: str = Field(description="One sentence")


class ResponseAnalysis(ResponseExtraction):
    engine: str = ""
    note: NullStr = None


class ContactCheck(BaseModel):
    contact_type: Literal["phone", "email"]
    value: str
    validation_status: Literal["valid_format", "incomplete", "invalid"]
    flags: list[str] = []
