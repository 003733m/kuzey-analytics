"""Regression tests without contacting any LLM."""
import json
from pathlib import Path

import pytest

from src.semantic_evidence import (
    CityIndex, EntityClarification, refund_revenue_evidence,
)
from src.grounding import GroundedIntentPlanner
from src.providers.base import LLMResult


@pytest.mark.parametrize("question, expected", [
    ("Kayseri'deki müşterilerin net cirosu nedir?", "Kayseri"),
    ("Bursa'da yaşayan müşterilerden kaç sipariş geldi?", "Bursa"),
    ("Yenişehir şehrindeki müşterilerin cirosu nedir?", "Yenişehir"),
    ("Ankara Kitabı adlı ürünün satış adedi nedir?", None),
    ("2025 için şehir bazında ciro dağılımı", None),
    ("Mayıs'taki müşterilerin cirosu nedir?", None),
])
def test_city_evidence(question, expected):
    cities = CityIndex(["Kayseri", "Bursa", "Yenişehir", "Ankara"])
    assert cities.resolve(question) == expected


def test_city_multiple_and_exclusion():
    cities = CityIndex(["Ankara", "Bursa"])
    for question in (
        "Ankara ve Bursa'daki müşterilerin cirosu",
        "Ankara hariç müşterilerin cirosu",
        "Ankara dışındaki müşterilerin cirosu",
    ):
        with pytest.raises(EntityClarification):
            cities.resolve(question)


def test_unsupported_or_invented_city():
    cities = CityIndex(["Ankara"])
    with pytest.raises(EntityClarification):
        cities.resolve("2025 cirosu", "Bursa")


@pytest.mark.parametrize("question, expected", [
    ("İadeler sonrası ciro nedir?", ("net_revenue", False)),
    ("İade tutarı düşüldükten sonra ciro nedir?", ("net_revenue", False)),
    ("İadeleri düşmeden satış geliri ne kadar?", ("gross_revenue", False)),
    ("İade tutarları hariç ciro nedir?", ("gross_revenue", False)),
    ("Net ciro ve brüt ciro nedir?", (None, True)),
    ("İade edilen kaç ürün var?", (None, False)),
    ("2025 ciromuz nedir?", (None, False)),
    ("İadeleri hesaba katmak istiyorum", (None, False)),
    ("İadeler sonrası değil", (None, True)),
])
def test_refund_evidence(question, expected):
    assert refund_revenue_evidence(question) == expected


class FakeProvider:
    model = "fake-grounding"
    def __init__(self, output):
        self.output = output
    def generate(self, **kwargs):
        return LLMResult(
            content=json.dumps(self.output),
            model=self.model, latency_seconds=0.0,
            input_tokens=0, output_tokens=0, done_reason="stop",
        )


@pytest.mark.parametrize("question, raw, metric, city, month, expected_rows", [
    (
        "Ankara'daki müşterilerin 2025 Mayıs ayındaki iadeler sonrası cirosu nedir?",
        {"action": "query", "metric": "gross_revenue", "group_by": ["city"],
         "sort": "metric_desc", "limit": 1},
        "net_revenue", "Ankara", 5, [[47943.36]],
    ),
    (
        "2025 Şubat ayında Bursa'da yaşayan müşterilerden kaç sipariş geldi?",
        {"action": "query", "metric": "order_count"},
        "order_count", "Bursa", 2, [[9]],
    ),
])
def test_grounding_uses_database_and_evidence(question, raw, metric, city, month, expected_rows):
    db = Path("data/ecommerce_dev.db")
    if not db.is_file():
        pytest.skip("Development database not available")
    planner = GroundedIntentPlanner(FakeProvider(raw), db)
    intent, _ = planner.plan(question)
    assert intent.action == "query"
    assert intent.metric == metric
    assert intent.city == city
    assert intent.year == 2025 and intent.month == month
    assert intent.group_by == [] and intent.limit is None

    from src.compiler import compile_intent
    from src.executor import SecureExecutor
    compiled = compile_intent(intent, planner.reporting_years)
    rows = SecureExecutor(db).execute(compiled.sql, compiled.params).rows
    assert rows == expected_rows
