from __future__ import annotations

import asyncio
import random
import re
from datetime import date, datetime
from typing import Any

from bs4 import BeautifulSoup

from app.data.mock_db import MockMerchantDealStore
from app.tools.base import StructuredTool, ToolContext, ToolSpec
from app.tools.errors import (
    PersistentToolError,
    RateLimitError,
    SchemaValidationError,
    TimeoutError,
    TransientToolError,
)
from app.tools.schemas import (
    CompareDbRequest,
    CompareDbResponse,
    DealComparisonRecord,
    DealRecord,
    ExtractDealsRequest,
    ExtractDealsResponse,
    FetchHtmlRequest,
    FetchHtmlResponse,
    FlakyNetworkRequest,
    FlakyNetworkResponse,
    GoogleCacheRequest,
    GoogleCacheResponse,
    JsRenderRequest,
    JsRenderResponse,
    ParsedSection,
    ParseHtmlRequest,
    ParseHtmlResponse,
)


def _tool_spec(
    name: str,
    description: str,
    request_schema: type[Any],
    response_schema: type[Any],
    *,
    timeout_seconds: float = 2.0,
    tags: list[str] | None = None,
) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        input_schema=request_schema,
        output_schema=response_schema,
        timeout_seconds=timeout_seconds,
        tags=tags or ["merchant-audit"],
    )


def _guess_deal_type(text: str) -> str:
    lowered = text.lower()
    if "bank" in lowered:
        return "bank-offer"
    if "free delivery" in lowered or "delivery" in lowered:
        return "service"
    if "buy 1 get 1" in lowered or "bogo" in lowered:
        return "bundle"
    if "combo" in lowered:
        return "bundle"
    return "coupon"


def _parse_expiry(text: str) -> date | None:
    patterns = [
        r"(?:valid till|expires|until)\s+(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
        r"(?:valid till|expires|until)\s+(\d{4}-\d{2}-\d{2})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if not match:
            continue
        raw = match.group(1)
        for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt).date()
            except ValueError:
                continue
    return None


def _extract_discount(text: str) -> str | None:
    patterns = [r"(\d{1,3}% off)", r"flat\s+(₹?\d+[kK]?)\s+off", r"(₹\d+)", r"(\d+%?)"]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).replace("  ", " ").strip()
    return None


def _extract_coupon(text: str) -> str | None:
    match = re.search(r"(?:code|coupon)\s+([A-Z0-9]{4,16})", text, flags=re.IGNORECASE)
    return match.group(1).upper() if match else None


def _normalize_headline(text: str) -> str:
    return " ".join(text.split()).strip()


class FetchHtmlTool(StructuredTool[FetchHtmlRequest, FetchHtmlResponse]):
    def __init__(
        self, store: MockMerchantDealStore, *, latency_floor_ms: int = 120
    ) -> None:
        super().__init__(
            _tool_spec(
                "fetch_html_tool",
                "Fetch merchant HTML from the origin page.",
                FetchHtmlRequest,
                FetchHtmlResponse,
                timeout_seconds=2.5,
            )
        )
        self.store = store
        self.latency_floor_ms = latency_floor_ms

    async def _execute(
        self, input_data: FetchHtmlRequest, context: ToolContext
    ) -> FetchHtmlResponse:
        fixture = self.store.get_fixture(input_data.merchant_id)
        latency_ms = input_data.simulate_latency_ms or random.randint(
            self.latency_floor_ms, self.latency_floor_ms + 180
        )
        if input_data.force_timeout:
            latency_ms = int(input_data.timeout_seconds * 1000) + 50
        if latency_ms > int(input_data.timeout_seconds * 1000):
            raise TimeoutError(
                "origin fetch exceeded timeout",
                details={
                    "merchant_id": input_data.merchant_id,
                    "latency_ms": latency_ms,
                },
            )
        await asyncio.sleep(latency_ms / 1000)
        if input_data.force_rate_limit or (
            input_data.allow_rate_limit and random.random() < 0.15
        ):
            raise RateLimitError(
                "origin fetch rate limited",
                details={
                    "status_code": 429,
                    "merchant_id": input_data.merchant_id,
                    "url": input_data.url,
                },
            )
        html = fixture.origin_html
        if not html and input_data.use_cache_fallback:
            html = fixture.cached_html
        if not html:
            raise PersistentToolError(
                "origin page returned no HTML",
                details={"merchant_id": input_data.merchant_id, "url": input_data.url},
            )
        return FetchHtmlResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=latency_ms,
            token_estimate=max(48, len(html) // 3),
            confidence=0.98,
            source="origin",
            html=html,
            final_url=input_data.url,
            status_code=200,
            content_length=len(html),
        )


class ParseHtmlTool(StructuredTool[ParseHtmlRequest, ParseHtmlResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "parse_html_tool",
                "Parse HTML into a structured merchant layout.",
                ParseHtmlRequest,
                ParseHtmlResponse,
                timeout_seconds=2.0,
            )
        )
        self.store = store

    async def _execute(
        self, input_data: ParseHtmlRequest, context: ToolContext
    ) -> ParseHtmlResponse:
        await asyncio.sleep(0)
        soup = BeautifulSoup(input_data.html, "html.parser")
        title = (
            soup.title.get_text(" ", strip=True)
            if soup.title
            else input_data.merchant_name
        )
        meta_description_tag = soup.find("meta", attrs={"name": "description"})
        meta_description = (
            meta_description_tag.get("content", "") if meta_description_tag else ""
        )
        sections: list[ParsedSection] = []
        structured_text: list[str] = []
        links: list[str] = []

        for anchor in soup.find_all("a", href=True):
            links.append(anchor["href"])

        candidate_nodes = soup.find_all(["section", "article", "div", "li", "p"])
        malformed_nodes = 0
        for node in candidate_nodes:
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            heading = ""
            heading_tag = node.find(["h1", "h2", "h3", "h4", "strong"])
            if heading_tag:
                heading = heading_tag.get_text(" ", strip=True)
            if node.name == "div" and len(text) < 12 and not heading:
                malformed_nodes += 1
            sections.append(
                ParsedSection(
                    heading=heading or text[:80],
                    text=text,
                    tag=node.name,
                    attributes={
                        k: str(v) for k, v in node.attrs.items() if isinstance(v, str)
                    },
                )
            )
            structured_text.append(text)

        if not sections:
            raise SchemaValidationError(
                "unable to parse merchant HTML into sections",
                details={"merchant_id": input_data.merchant_id},
            )

        return ParseHtmlResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=0,
            token_estimate=max(64, len(input_data.html) // 4),
            confidence=0.9 if malformed_nodes == 0 else 0.78,
            source=input_data.source_url,
            title=title,
            meta_description=meta_description,
            sections=sections,
            structured_text=structured_text,
            links=links,
            malformed_nodes=malformed_nodes,
        )


class ExtractDealsTool(StructuredTool[ExtractDealsRequest, ExtractDealsResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "extract_deals_tool",
                "Extract deal fields from parsed merchant content.",
                ExtractDealsRequest,
                ExtractDealsResponse,
                timeout_seconds=2.0,
            )
        )
        self.store = store

    async def _execute(
        self, input_data: ExtractDealsRequest, context: ToolContext
    ) -> ExtractDealsResponse:
        await asyncio.sleep(0)
        text_chunks = input_data.structured_text or [
            BeautifulSoup(input_data.html, "html.parser").get_text(" ", strip=True)
        ]
        deals: list[DealRecord] = []
        detected_patterns: list[str] = []
        for index, chunk in enumerate(text_chunks):
            normalized = _normalize_headline(chunk)
            discount = _extract_discount(normalized)
            coupon_code = _extract_coupon(normalized)
            expiry = _parse_expiry(normalized)
            if (
                discount
                or coupon_code
                or expiry
                or any(
                    token in normalized.lower()
                    for token in [
                        "offer",
                        "deal",
                        "discount",
                        "free delivery",
                        "bogo",
                        "bank",
                    ]
                )
            ):
                confidence = 0.55
                if discount:
                    confidence += 0.15
                if coupon_code:
                    confidence += 0.15
                if expiry:
                    confidence += 0.1
                if len(normalized.split()) > 6:
                    confidence += 0.05
                deals.append(
                    DealRecord(
                        deal_id=f"{input_data.merchant_id}-{index + 1}",
                        headline=normalized,
                        discount=discount,
                        coupon_code=coupon_code,
                        expiry=expiry,
                        conditions=(
                            None if "terms" not in normalized.lower() else normalized
                        ),
                        deal_type=_guess_deal_type(normalized),
                        confidence=min(confidence, 0.98),
                        source_section=(
                            input_data.sections[0].heading
                            if input_data.sections
                            else None
                        ),
                        raw_text=chunk,
                    )
                )
                detected_patterns.append(chunk[:80])

        if not deals:
            raise SchemaValidationError(
                "no deal patterns were detected",
                details={
                    "merchant_id": input_data.merchant_id,
                    "merchant_name": input_data.merchant_name,
                },
            )

        # noisy but realistic: surface a synthetic low-confidence deal when the HTML is malformed
        if len(deals) == 1 and "malformed" in input_data.html.lower():
            deals[0].confidence = min(deals[0].confidence, 0.62)

        return ExtractDealsResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=0,
            token_estimate=max(64, len(input_data.html) // 4),
            confidence=max(deal.confidence for deal in deals),
            source=input_data.source_url,
            deals=deals,
            detected_patterns=detected_patterns,
        )


class CompareDbTool(StructuredTool[CompareDbRequest, CompareDbResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "compare_db_tool",
                "Compare extracted deals against the mock merchant DB.",
                CompareDbRequest,
                CompareDbResponse,
                timeout_seconds=2.0,
            )
        )
        self.store = store

    async def _execute(
        self, input_data: CompareDbRequest, context: ToolContext
    ) -> CompareDbResponse:
        await asyncio.sleep(0)
        outcomes = self.store.compare_deals(
            input_data.merchant_id,
            [deal.model_dump(mode="python") for deal in input_data.extracted_deals],
        )
        records: list[DealComparisonRecord] = []
        counts = {"Fresh": 0, "Stale": 0, "Missing": 0, "Updated": 0}
        for outcome in outcomes:
            counts[outcome.classification] += 1
            records.append(
                DealComparisonRecord(
                    deal_id=str(
                        outcome.extracted_snapshot.get("deal_id")
                        or outcome.db_snapshot.get("deal_id")
                        or f"{input_data.merchant_id}-{len(records) + 1}"
                    ),
                    headline=str(
                        outcome.extracted_snapshot.get("headline")
                        or outcome.db_snapshot.get("headline")
                        or "Unknown deal"
                    ),
                    classification=outcome.classification,
                    reason=outcome.reason,
                    db_snapshot=outcome.db_snapshot,
                    extracted_snapshot=outcome.extracted_snapshot,
                )
            )
        return CompareDbResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=0,
            token_estimate=max(48, len(records) * 24),
            confidence=0.84,
            source=input_data.source_url,
            comparisons=records,
            fresh_count=counts["Fresh"],
            stale_count=counts["Stale"],
            missing_count=counts["Missing"],
            updated_count=counts["Updated"],
        )


class GoogleCacheTool(StructuredTool[GoogleCacheRequest, GoogleCacheResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "google_cache_tool",
                "Recover merchant HTML from a simulated cache snapshot.",
                GoogleCacheRequest,
                GoogleCacheResponse,
                timeout_seconds=1.5,
            )
        )
        self.store = store

    async def _execute(
        self, input_data: GoogleCacheRequest, context: ToolContext
    ) -> GoogleCacheResponse:
        fixture = self.store.get_fixture(input_data.merchant_id)
        await asyncio.sleep(random.uniform(0.05, 0.2))
        cached_html = fixture.cached_html
        if not cached_html:
            raise PersistentToolError(
                "google cache had no usable snapshot",
                details={
                    "merchant_id": input_data.merchant_id,
                    "cache_key": input_data.cache_key,
                },
            )
        return GoogleCacheResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=0,
            token_estimate=max(32, len(cached_html) // 4),
            confidence=0.76,
            source="google-cache",
            cached_html=cached_html,
            cache_key=input_data.cache_key or f"cache:{input_data.merchant_id}",
            cache_age_days=random.randint(1, 7),
        )


class JsRenderTool(StructuredTool[JsRenderRequest, JsRenderResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "js_render_tool",
                "Simulate a browser rendering pass after origin fetch failures.",
                JsRenderRequest,
                JsRenderResponse,
                timeout_seconds=3.0,
            )
        )
        self.store = store

    async def _execute(
        self, input_data: JsRenderRequest, context: ToolContext
    ) -> JsRenderResponse:
        fixture = self.store.get_fixture(input_data.merchant_id)
        latency_ms = input_data.simulate_latency_ms or random.randint(220, 520)
        if latency_ms > 2800:
            raise TimeoutError(
                "browser rendering timed out",
                details={"merchant_id": input_data.merchant_id, "url": input_data.url},
            )
        await asyncio.sleep(latency_ms / 1000)
        rendered_html = fixture.rendered_html or input_data.html
        if random.random() < 0.05:
            raise TransientToolError(
                "browser context dropped during rendering",
                details={"merchant_id": input_data.merchant_id},
            )
        return JsRenderResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=latency_ms,
            token_estimate=max(64, len(rendered_html) // 3),
            confidence=0.83,
            source="playwright-sim",
            rendered_html=rendered_html,
            render_time_ms=latency_ms,
            dom_nodes=rendered_html.count("<"),
        )


class FlakyNetworkTool(StructuredTool[FlakyNetworkRequest, FlakyNetworkResponse]):
    def __init__(self, store: MockMerchantDealStore) -> None:
        super().__init__(
            _tool_spec(
                "flaky_network_tool",
                "Intentional flaky tool to exercise retry and recovery paths.",
                FlakyNetworkRequest,
                FlakyNetworkResponse,
                timeout_seconds=1.0,
                tags=["testing", "merchant-audit"],
            ),
        )
        self.store = store

    async def _execute(
        self, input_data: FlakyNetworkRequest, context: ToolContext
    ) -> FlakyNetworkResponse:
        await asyncio.sleep(random.uniform(0.02, 0.12))
        if random.random() < input_data.failure_probability:
            raise RateLimitError(
                "flaky network tool randomly failed",
                details={
                    "status_code": 429,
                    "endpoint": input_data.endpoint,
                    "merchant_id": input_data.merchant_id,
                },
            )
        return FlakyNetworkResponse(
            tool_name=self.spec.name,
            merchant_id=input_data.merchant_id,
            merchant_name=input_data.merchant_name,
            success=True,
            latency_ms=0,
            token_estimate=max(24, len(str(input_data.payload)) // 2),
            confidence=0.5,
            source="synthetic-network",
            echo={
                "endpoint": input_data.endpoint,
                "payload": input_data.payload,
                "merchant_name": input_data.merchant_name,
            },
            attempt=random.randint(1, 3),
        )
