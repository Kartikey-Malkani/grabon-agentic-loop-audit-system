from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.data.merchants import MERCHANT_FIXTURES, MerchantDealFixture


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.lower().split())


def _normalize_discount(value: str | None) -> str:
    if not value:
        return ""
    cleaned = value.replace("Rs.", "₹").replace("rs.", "₹").replace(" ", "")
    return cleaned.lower()


def _normalize_date(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


@dataclass(slots=True)
class ComparisonOutcome:
    classification: str
    reason: str
    db_snapshot: dict[str, Any]
    extracted_snapshot: dict[str, Any]


class MockMerchantDealStore:
    def __init__(self, fixtures: dict[str, MerchantDealFixture] | None = None) -> None:
        self._fixtures = fixtures or MERCHANT_FIXTURES

    def get_fixture(self, merchant_id: str) -> MerchantDealFixture:
        try:
            return self._fixtures[merchant_id]
        except KeyError as exc:
            raise KeyError(f"Unknown merchant fixture '{merchant_id}'") from exc

    def compare_deals(
        self, merchant_id: str, deals: list[dict[str, Any]]
    ) -> list[ComparisonOutcome]:
        fixture = self.get_fixture(merchant_id)
        canonical = fixture.canonical_deals
        matched_ids: set[str] = set()
        outcomes: list[ComparisonOutcome] = []

        for deal in deals:
            match = self._find_match(deal, canonical)
            if match is None:
                outcomes.append(
                    ComparisonOutcome(
                        classification="Fresh",
                        reason="No canonical record matched; treating as newly observed deal",
                        db_snapshot={},
                        extracted_snapshot=deal,
                    )
                )
                continue

            matched_ids.add(match["deal_id"])
            classification, reason = self._classify_against_db(deal, match)
            outcomes.append(
                ComparisonOutcome(
                    classification=classification,
                    reason=reason,
                    db_snapshot=match,
                    extracted_snapshot=deal,
                )
            )

        for canonical_deal in canonical:
            if canonical_deal["deal_id"] not in matched_ids:
                outcomes.append(
                    ComparisonOutcome(
                        classification="Missing",
                        reason="Canonical deal missing from current extraction",
                        db_snapshot=canonical_deal,
                        extracted_snapshot={},
                    )
                )

        return outcomes

    def _find_match(
        self, deal: dict[str, Any], canonical: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        normalized_headline = _normalize_text(deal.get("headline"))
        normalized_code = _normalize_text(deal.get("coupon_code"))
        normalized_discount = _normalize_discount(deal.get("discount"))

        for candidate in canonical:
            if normalized_code and normalized_code == _normalize_text(
                candidate.get("coupon_code")
            ):
                return candidate
            if normalized_headline and normalized_headline == _normalize_text(
                candidate.get("headline")
            ):
                return candidate
            if normalized_discount and normalized_discount == _normalize_discount(
                candidate.get("discount")
            ):
                return candidate
        return None

    def _classify_against_db(
        self, deal: dict[str, Any], match: dict[str, Any]
    ) -> tuple[str, str]:
        extracted_expiry = _normalize_date(deal.get("expiry"))
        db_expiry = _normalize_date(match.get("expiry"))
        extracted_discount = _normalize_discount(deal.get("discount"))
        db_discount = _normalize_discount(match.get("discount"))
        extracted_code = _normalize_text(deal.get("coupon_code"))
        db_code = _normalize_text(match.get("coupon_code"))

        if match.get("status") == "Stale":
            return "Stale", "Canonical record is marked stale in mock DB"
        if extracted_expiry and db_expiry and extracted_expiry != db_expiry:
            return "Updated", "Expiry date differs from mock DB"
        if extracted_discount and db_discount and extracted_discount != db_discount:
            return "Updated", "Discount differs from mock DB"
        if extracted_code and db_code and extracted_code != db_code:
            return "Updated", "Coupon code differs from mock DB"
        return "Fresh", "Extraction matches canonical mock DB state"
