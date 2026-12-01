from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, StringConstraints

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class Channel(StrEnum):
    ai = "ai"
    market = "market"
LABELS = {Channel.ai: "AI 기술", Channel.market: "경제 시황"}


class Reference(BaseModel):
    publisher: str
    url: HttpUrl
    published: AwareDatetime
    kind: Literal["media", "research", "official", "market_data"]
    rights: str = ""
    terms_url: HttpUrl | None = None


class News(BaseModel):
    channel: Channel
    title: str
    facts: str
    published: AwareDatetime
    collected: AwareDatetime
    url: HttpUrl
    publisher: str
    license: str
    sample: bool = False
    chart: list[float] = Field(default_factory=list)
    chart_labels: list[str] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    edition: Literal["morning", "close"] | None = None


class NewsCard(BaseModel):
    headline: Line
    body: Line
    show_chart: bool = False


class Story(BaseModel):
    title: Line
    detail: Line
    action: Line
    description: Annotated[str, StringConstraints(min_length=1, max_length=600)]
    hashtags: list[str] = Field(min_length=1, max_length=8)
    importance: int = Field(ge=1, le=10)
    confidence: int = Field(ge=1, le=10)
    usefulness: int = Field(ge=1, le=10)
    outlook: str = ""
    cards: list[NewsCard] = Field(default_factory=list, max_length=5)


class MediaAsset(BaseModel):
    source_url: HttpUrl
    rights_holder: str
    license_url: HttpUrl
    checked_at: AwareDatetime
    kind: Literal["image", "video"]
    license: Literal["official-permission", "CC0", "Public Domain", "CC BY", "unknown"]
    commercial_use: bool = False
    edits_allowed: bool = False
    additional_rights_cleared: bool = False
    edited: bool = False
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
