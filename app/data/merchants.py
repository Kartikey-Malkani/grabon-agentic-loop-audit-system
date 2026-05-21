from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class MerchantDealFixture:
    merchant_id: str
    merchant_name: str
    url: str
    origin_html: str
    cached_html: str
    rendered_html: str
    canonical_deals: list[dict[str, object]]


AMAZON_FIXTURE = MerchantDealFixture(
    merchant_id="amazon",
    merchant_name="Amazon",
    url="https://www.amazon.in/deals",
    origin_html="""
    <html><body>
      <section id="deal-of-day"><h2>Deal of the Day</h2>
        <div class="deal-card"><span class="headline">Flat 30% off on Echo devices</span>
        <span class="coupon">Use code ECHO30</span><span class="expiry">Valid till 31 May 2026</span></div>
        <div class="deal-card stale"><span class="headline">Save 15% on Kindle</span>
        <span class="coupon">Use code KINDLE15</span><span class="expiry">Expired on 12 May 2026</span></div>
      </section></body></html>
    """,
    cached_html="""
    <html><body><div class="cached-deal">Amazon cache snapshot: Flat 30% off on Echo devices; code ECHO30; valid till 31 May 2026</div></body></html>
    """,
    rendered_html="""
    <html><body><section class="rendered"><article class="deal-card"><h3>Flat 30% off on Echo devices</h3><p>Use code ECHO30</p></article><article class="deal-card"><h3>Save 15% on Kindle</h3><p>Use code KINDLE15</p></article></section></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "amazon-echo-30",
            "headline": "Flat 30% off on Echo devices",
            "discount": "30%",
            "coupon_code": "ECHO30",
            "expiry": date(2026, 5, 31),
            "conditions": "Prime members only",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "amazon-kindle-15",
            "headline": "Save 15% on Kindle",
            "discount": "15%",
            "coupon_code": "KINDLE15",
            "expiry": date(2026, 5, 12),
            "conditions": "Expired inventory cleanup",
            "deal_type": "coupon",
            "status": "Stale",
        },
    ],
)

MYNTRA_FIXTURE = MerchantDealFixture(
    merchant_id="myntra",
    merchant_name="Myntra",
    url="https://www.myntra.com/offers",
    origin_html="""
    <html><body><div class="offers-list"><div class="offer">
      <h4>Flat 40% off on summer wear</h4><p>Use code SUMMER40</p><p>Expires 02 Jun 2026</p><p>Min purchase ₹1499</p>
    </div><div class="offer malformed">
      <h4>Extra 10% off prepaid orders</h4><p>Code PREPAID10</p><p>Terms apply</p>
    </div></div></body></html>
    """,
    cached_html="""
    <html><body><div class="cache-note">Myntra cached offer: Flat 40% off on summer wear, code SUMMER40, expires 02 Jun 2026</div></body></html>
    """,
    rendered_html="""
    <html><body><main><section><article class="deal-card">Flat 40% off on summer wear - Use code SUMMER40 - Expires 02 Jun 2026</article><article class="deal-card">Extra 10% off prepaid orders - Code PREPAID10</article></section></main></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "myntra-summer-40",
            "headline": "Flat 40% off on summer wear",
            "discount": "40%",
            "coupon_code": "SUMMER40",
            "expiry": date(2026, 6, 2),
            "conditions": "Min purchase ₹1499",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "myntra-prepaid-10",
            "headline": "Extra 10% off prepaid orders",
            "discount": "10%",
            "coupon_code": "PREPAID10",
            "expiry": None,
            "conditions": "Terms apply",
            "deal_type": "coupon",
            "status": "Updated",
        },
    ],
)

ZOMATO_FIXTURE = MerchantDealFixture(
    merchant_id="zomato",
    merchant_name="Zomato",
    url="https://www.zomato.com/offers",
    origin_html="""
    <html><body><ul class="promo-list">
      <li class="promo"><strong>Flat ₹200 off</strong><span>Code ZOM200</span><span>Until 30 May 2026</span></li>
      <li class="promo"><strong>Free delivery on weekend</strong><span>Auto-applied</span><span>Valid every Sunday</span></li>
    </ul></body></html>
    """,
    cached_html="""
    <html><body><div class="cached-promo">Zomato cache: Flat ₹200 off | Code ZOM200 | Until 30 May 2026</div></body></html>
    """,
    rendered_html="""
    <html><body><section class="promos"><article>Flat ₹200 off. Code ZOM200. Until 30 May 2026.</article><article>Free delivery on weekend. Auto-applied.</article></section></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "zomato-200",
            "headline": "Flat ₹200 off",
            "discount": "₹200",
            "coupon_code": "ZOM200",
            "expiry": date(2026, 5, 30),
            "conditions": "Min order ₹799",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "zomato-free-delivery",
            "headline": "Free delivery on weekend",
            "discount": None,
            "coupon_code": None,
            "expiry": None,
            "conditions": "Valid every Sunday",
            "deal_type": "service",
            "status": "Missing",
        },
    ],
)

SWIGGY_FIXTURE = MerchantDealFixture(
    merchant_id="swiggy",
    merchant_name="Swiggy",
    url="https://www.swiggy.com/offers",
    origin_html="""
    <html><body><div class="cards">
      <div class="card"><p>Get 25% off on first order</p><p>Code WELCOME25</p><p>Expires 31 May 2026</p></div>
      <div class="card"><p>Extra Rs.75 off on orders above Rs.399</p><p>Code SWIG75</p></div>
      <div class="card malformed"><p>2+1 combo offer</p></div>
    </div></body></html>
    """,
    cached_html="""
    <html><body><div class="cache-note">Swiggy cache snapshot: 25% off first order, code WELCOME25, expires 31 May 2026</div></body></html>
    """,
    rendered_html="""
    <html><body><section><article>Get 25% off on first order - Code WELCOME25 - Expires 31 May 2026</article><article>Extra Rs.75 off on orders above Rs.399 - Code SWIG75</article><article>2+1 combo offer</article></section></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "swiggy-welcome-25",
            "headline": "Get 25% off on first order",
            "discount": "25%",
            "coupon_code": "WELCOME25",
            "expiry": date(2026, 5, 31),
            "conditions": "First order only",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "swiggy-swig75",
            "headline": "Extra Rs.75 off on orders above Rs.399",
            "discount": "₹75",
            "coupon_code": "SWIG75",
            "expiry": None,
            "conditions": "Minimum order ₹399",
            "deal_type": "coupon",
            "status": "Updated",
        },
    ],
)

NYKAA_FIXTURE = MerchantDealFixture(
    merchant_id="nykaa",
    merchant_name="Nykaa",
    url="https://www.nykaa.com/offers",
    origin_html="""
    <html><body><div class="beauty-offers">
      <article><h3>Flat 20% off on skincare</h3><p>Code GLOW20</p><p>Valid till 29 May 2026</p></article>
      <article><h3>Buy 1 Get 1 on lipsticks</h3><p>Auto applied</p><p>Limited stock</p></article>
    </div></body></html>
    """,
    cached_html="""
    <html><body><div class="cache-note">Nykaa cache: Flat 20% off on skincare | GLOW20</div></body></html>
    """,
    rendered_html="""
    <html><body><section><article>Flat 20% off on skincare - Code GLOW20 - Valid till 29 May 2026</article><article>Buy 1 Get 1 on lipsticks - Auto applied</article></section></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "nykaa-skincare-20",
            "headline": "Flat 20% off on skincare",
            "discount": "20%",
            "coupon_code": "GLOW20",
            "expiry": date(2026, 5, 29),
            "conditions": "Selected brands only",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "nykaa-bogo-lipsticks",
            "headline": "Buy 1 Get 1 on lipsticks",
            "discount": "BOGO",
            "coupon_code": None,
            "expiry": None,
            "conditions": "Limited stock",
            "deal_type": "bundle",
            "status": "Updated",
        },
    ],
)

FLIPKART_FIXTURE = MerchantDealFixture(
    merchant_id="flipkart",
    merchant_name="Flipkart",
    url="https://www.flipkart.com/offers",
    origin_html="""
    <html><body><div class="ofr">
      <div class="deal-row"><span>Flat 50% off on headphones</span><em>Code SOUND50</em><em>Expires 31 May 2026</em></div>
      <div class="deal-row"><span>Bank offer: 10% instant discount</span><em>HDFC10</em><em>Valid on cards</em></div>
      <div class="deal-row malformed"><span>Deal ends soon</span></div>
    </div></body></html>
    """,
    cached_html="""
    <html><body><div class="cache-note">Flipkart cache: Flat 50% off on headphones | SOUND50 | Expires 31 May 2026</div></body></html>
    """,
    rendered_html="""
    <html><body><section><article>Flat 50% off on headphones - Code SOUND50 - Expires 31 May 2026</article><article>Bank offer: 10% instant discount - HDFC10</article></section></body></html>
    """,
    canonical_deals=[
        {
            "deal_id": "flipkart-headphones-50",
            "headline": "Flat 50% off on headphones",
            "discount": "50%",
            "coupon_code": "SOUND50",
            "expiry": date(2026, 5, 31),
            "conditions": "Selected models only",
            "deal_type": "coupon",
            "status": "Fresh",
        },
        {
            "deal_id": "flipkart-hdfc-10",
            "headline": "Bank offer: 10% instant discount",
            "discount": "10%",
            "coupon_code": "HDFC10",
            "expiry": None,
            "conditions": "Valid on cards",
            "deal_type": "bank-offer",
            "status": "Stale",
        },
    ],
)

MERCHANT_FIXTURES: dict[str, MerchantDealFixture] = {
    fixture.merchant_id: fixture
    for fixture in [
        AMAZON_FIXTURE,
        MYNTRA_FIXTURE,
        ZOMATO_FIXTURE,
        SWIGGY_FIXTURE,
        NYKAA_FIXTURE,
        FLIPKART_FIXTURE,
    ]
}
