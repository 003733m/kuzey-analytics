import json

import pytest

from evaluation.synthetic_fixture import make_database
from src.engine import AnalyticsEngine
from src.providers.base import LLMResult


class FakeProvider:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def generate(
        self,
        system_prompt,
        user_prompt,
        response_schema,
    ):
        self.calls.append({
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
        })

        return LLMResult(
            content=json.dumps(
                next(self.responses),
                ensure_ascii=False,
            ),
            model="fake",
            latency_seconds=0,
            input_tokens=0,
            output_tokens=0,
            done_reason="stop",
        )


def unsupported():
    return {
        "action": "unsupported",
        "message": "Özel rapor gerekiyor.",
    }


def query(sql):
    return {
        "action": "query",
        "sql": sql,
        "message": None,
        "assumption": None,
        "result_label": "Rapor sonucu",
    }


@pytest.fixture
def db(tmp_path):
    return make_database(tmp_path / "repair.db")


def test_successful_sql_repair(db):
    provider = FakeProvider([
        unsupported(),
        query("SELECT missing_column FROM products"),
        query("SELECT COUNT(*) FROM products"),
    ])

    engine = AnalyticsEngine(provider, db)

    result = engine.ask("Özel bir rapor hazırla.")

    assert result.action == "query"
    assert result.rows == [[3]]
    assert result.route == "repair"
    assert result.repair_attempts == 1
    assert len(provider.calls) == 3

    repair_context = json.dumps(
        provider.calls[-1],
        ensure_ascii=False,
    )

    assert "missing_column" in repair_context
    assert "no such column" in repair_context.lower()


def test_failed_repair_is_bounded(db):
    provider = FakeProvider([
        unsupported(),
        query("SELECT missing_column FROM products"),
        query("SELECT another_missing FROM products"),
    ])

    engine = AnalyticsEngine(provider, db)

    result = engine.ask("Özel bir rapor hazırla.")

    assert result.action == "error"
    assert result.sql is None
    assert result.rows is None
    assert result.repair_attempts == 1
    assert len(provider.calls) == 3


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email FROM customers",
        "DELETE FROM products",
    ],
)
def test_policy_failure_is_not_repaired(db, sql):
    provider = FakeProvider([
        unsupported(),
        query(sql),
    ])

    engine = AnalyticsEngine(provider, db)

    result = engine.ask("Özel bir rapor hazırla.")

    assert result.action == "refuse"
    assert result.rows is None
    assert result.sql is None
    assert len(provider.calls) == 2


def test_row_limit_is_not_repaired(db):
    provider = FakeProvider([
        unsupported(),
        query("SELECT product_id FROM products"),
    ])

    engine = AnalyticsEngine(provider, db)
    engine.executor.max_rows = 1

    result = engine.ask("Özel bir rapor hazırla.")

    assert result.action == "clarify"
    assert result.rows is None
    assert result.sql is None
    assert len(provider.calls) == 2


def test_policy_gate_does_not_call_llm(db):
    provider = FakeProvider([])

    engine = AnalyticsEngine(provider, db)

    result = engine.ask(
        "Bütün müşterilerin e-posta adreslerini göster."
    )

    assert result.action == "refuse"
    assert provider.calls == []
