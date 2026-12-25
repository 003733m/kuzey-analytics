import json

import pytest

from evaluation.synthetic_fixture import make_database
from src.engine import AnalyticsEngine
from src.providers.base import LLMResult


class NeverCallProvider:
    def generate(self, *args, **kwargs):
        raise AssertionError(
            "Simple revenue requests must not call the LLM."
        )


class FakeProvider:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def generate(self, *args, **kwargs):
        self.calls += 1

        if self.calls > 1:
            raise AssertionError("Unexpected fallback call")

        return LLMResult(
            content=json.dumps(
                self.response,
                ensure_ascii=False,
            ),
            model="fake",
            latency_seconds=0,
            input_tokens=0,
            output_tokens=0,
            done_reason="stop",
        )


@pytest.fixture
def db(tmp_path):
    return make_database(tmp_path / "revenue.db")


@pytest.mark.parametrize(
    "question, expected",
    [
        ("2027 yılında brüt ciromuz nedir?", [[420]]),
        ("2027 yılında net ciromuz nedir?", [[270]]),
        (
            "Atölye kategorisinin alt kategoriler dahil "
            "2027 cirosu nedir?",
            [[420]],
        ),
        (
            "2027 yılında aylara göre net ciro nasıl dağıldı?",
            [
                ["2027-01", 160],
                ["2027-02", -20],
                ["2027-12", 130],
            ],
        ),
    ],
)
def test_deterministic_revenue(db, question, expected):
    engine = AnalyticsEngine(NeverCallProvider(), db)

    result = engine.ask(question)

    assert result.action == "query"
    assert result.route == "compiler"
    assert result.rows == expected
    assert "TL" in result.answer


@pytest.mark.parametrize(
    "question, wrong_metric, expected",
    [
        (
            "2027 yılında Ankara şehrinin net cirosu nedir?",
            "gross_revenue",
            [[110]],
        ),
        (
            "2027 yılında Ankara şehrinin brüt cirosu nedir?",
            "net_revenue",
            [[130]],
        ),
    ],
)
def test_revenue_metric_cannot_be_swapped(
    db, question, wrong_metric, expected
):
    provider = FakeProvider({
        "action": "query",
        "metric": wrong_metric,
        "city": "Ankara",
    })

    engine = AnalyticsEngine(provider, db)

    result = engine.ask(question)

    assert result.action == "query"
    assert result.rows == expected
    assert provider.calls == 1


def test_revenue_cannot_use_free_sql_fallback(db):
    provider = FakeProvider({
        "action": "unsupported",
        "message": "Bu kapsam desteklenmiyor.",
    })

    engine = AnalyticsEngine(provider, db)

    result = engine.ask(
        "2027 yılında Ankara şehrinin cirosu nedir?"
    )

    assert result.action == "clarify"
    assert result.rows is None
    assert result.sql is None
    assert provider.calls == 1
