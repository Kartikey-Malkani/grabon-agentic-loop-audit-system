from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.tools.base import ToolTelemetry


class MerchantRequestBase(BaseModel):
    merchant_id: str
    merchant_name: str
    source_url: str | None = None
    latency_hint_ms: int = 0
    token_budget_hint: int = 0


class FetchHtmlRequest(MerchantRequestBase):
    url: str
    simulate_latency_ms: int | None = None
    timeout_seconds: float = 1.5
    allow_rate_limit: bool = True
    use_cache_fallback: bool = True
    force_rate_limit: bool = False
    force_timeout: bool = False


class FetchHtmlResponse(ToolTelemetry):
    html: str = ""
    final_url: str = ""
    status_code: int = 200
    content_length: int = 0


class ParseHtmlRequest(MerchantRequestBase):
    html: str


class ParsedSection(BaseModel):
    heading: str
    text: str
    tag: str
    attributes: dict[str, str] = Field(default_factory=dict)


class ParseHtmlResponse(ToolTelemetry):
    title: str = ""
    meta_description: str = ""
    sections: list[ParsedSection] = Field(default_factory=list)
    structured_text: list[str] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)
    malformed_nodes: int = 0


class ExtractDealsRequest(MerchantRequestBase):
    html: str
    sections: list[ParsedSection] = Field(default_factory=list)
    structured_text: list[str] = Field(default_factory=list)


class DealRecord(BaseModel):
    deal_id: str
    headline: str
    discount: str | None = None
    coupon_code: str | None = None
    expiry: date | None = None
    conditions: str | None = None
    deal_type: str
    confidence: float = 0.0
    source_section: str | None = None
    raw_text: str = ""


class ExtractDealsResponse(ToolTelemetry):
    deals: list[DealRecord] = Field(default_factory=list)
    detected_patterns: list[str] = Field(default_factory=list)


class CompareDbRequest(MerchantRequestBase):
    extracted_deals: list[DealRecord] = Field(default_factory=list)


DealClassification = Literal["Fresh", "Stale", "Missing", "Updated"]


class DealComparisonRecord(BaseModel):
    deal_id: str
    headline: str
    classification: DealClassification
    reason: str
    db_snapshot: dict[str, object] = Field(default_factory=dict)
    extracted_snapshot: dict[str, object] = Field(default_factory=dict)


class CompareDbResponse(ToolTelemetry):
    comparisons: list[DealComparisonRecord] = Field(default_factory=list)
    fresh_count: int = 0
    stale_count: int = 0
    missing_count: int = 0
    updated_count: int = 0


class GoogleCacheRequest(MerchantRequestBase):
    url: str
    cache_key: str | None = None


class GoogleCacheResponse(ToolTelemetry):
    cached_html: str = ""
    cache_key: str = ""
    cache_age_days: int = 0


class JsRenderRequest(MerchantRequestBase):
    url: str
    html: str = ""
    wait_for_selector: str = ".deal-card"
    simulate_latency_ms: int | None = None


class JsRenderResponse(ToolTelemetry):
    rendered_html: str = ""
    render_time_ms: int = 0
    dom_nodes: int = 0


class FlakyNetworkRequest(MerchantRequestBase):
    endpoint: str
    payload: dict[str, object] = Field(default_factory=dict)
    failure_probability: float = 0.3
    timeout_seconds: float = 1.0


class FlakyNetworkResponse(ToolTelemetry):
    echo: dict[str, object] = Field(default_factory=dict)
    attempt: int = 1
