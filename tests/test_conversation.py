"""Conversation regression tests without network or a running LLM."""
import json
import sqlite3
from pathlib import Path

import pytest

from src.conversation import ConversationSession, ConversationState, TurnDecision, merge_intent
from src.engine import AnalyticsEngine
from src.intent import QueryIntent
from src.providers.base import LLMResult


class FakeProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def generate(self, system_prompt, user_prompt, response_schema):
        self.calls.append((system_prompt, user_prompt))
        if not self.responses:
            raise AssertionError("Unexpected LLM call")
        return LLMResult(content=json.dumps(self.responses.pop(0)), model="fake",
                         latency_seconds=0, input_tokens=0, output_tokens=0, done_reason="stop")


@pytest.fixture
def small_db(tmp_path):
    path = tmp_path / "conversation.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE categories(category_id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER REFERENCES categories(category_id));
        CREATE TABLE customers(customer_id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, city TEXT, signup_date TEXT, is_deleted INTEGER);
        CREATE TABLE products(product_id INTEGER PRIMARY KEY, name TEXT, category_id INTEGER REFERENCES categories(category_id), list_price REAL, is_active INTEGER, description TEXT);
        CREATE TABLE orders(order_id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(customer_id), order_ts TEXT, status TEXT, coupon_code TEXT, shipping_fee REAL);
        CREATE TABLE order_items(order_item_id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(order_id), product_id INTEGER REFERENCES products(product_id), quantity INTEGER, unit_price REAL, discount_amount REAL);
        CREATE TABLE returns(return_id INTEGER PRIMARY KEY, order_item_id INTEGER REFERENCES order_items(order_item_id), return_date TEXT, quantity INTEGER, reason TEXT, refund_amount REAL);
        INSERT INTO categories VALUES(1,'Atölye',NULL);
        INSERT INTO customers VALUES(1,'Test Müşteri','private@example.org','Ankara','2026-01-01',0);
        INSERT INTO products VALUES(1,'Testere',1,100,1,NULL),(2,'Cetvel',1,20,0,NULL);
        INSERT INTO orders VALUES
          (1,1,'2026-12-31 22:00:00','delivered',NULL,5),
          (2,1,'2027-02-01 10:00:00','delivered',NULL,5),
          (3,1,'2027-04-10 10:00:00','cancelled',NULL,5),
          (4,1,'2028-01-10 10:00:00','delivered',NULL,5);
        INSERT INTO order_items VALUES(1,1,1,2,100,10),(2,2,2,1,20,0),(3,3,1,9,100,0),(4,4,1,1,100,0);
        INSERT INTO returns VALUES(1,1,'2027-02-02',1,'Test',50),(2,1,'2028-01-02',1,'Test',10);
        """)
    return path


def test_revenue_followups_and_context(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    first = session.ask("2027 yılında brüt ciromuz nedir?")
    assert first.rows == [[210]]
    assert first.intent.metric == "gross_revenue"
    assert len(provider.calls) == 0
    assert session.ask("Peki net ciro?").rows == [[160]]
    monthly = session.ask("Peki aylara göre?")
    assert monthly.rows == [["2027-01",190],["2027-02",-30]]
    assert session.ask("Sadece Şubat ayında?").rows == [["2027-02",-30]]
    assert session.state.last_intent.year == 2027
    assert session.state.last_intent.month == 2
    assert len(provider.calls) == 0
    assert set(first.to_record("test", "T")) == {"id","question","sql","rows","answer"}
    context = session.state.to_context()
    assert set(context) == {"last_successful_intent","pending_clarification"}
    assert "sql" not in context["last_successful_intent"]
    assert "rows" not in context["last_successful_intent"]


def test_pending_year_and_policy(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    first = session.ask("Nisan ayında kaç sipariş iptal edildi?")
    assert first.action == "clarify"
    assert session.state.pending is not None
    assert session.ask("2027 yılı.").rows == [[1]]
    state = session.state.to_context()
    result = session.ask("Bunların e-posta adreslerini göster.")
    assert result.action == "refuse" and result.sql is None
    assert session.state.to_context() == state
    assert len(provider.calls) == 0


def test_independent_sessions_and_new_topic(small_db):
    provider = FakeProvider()
    engine = AnalyticsEngine(provider, small_db)
    a, b = ConversationSession(engine, provider), ConversationSession(engine, provider)
    assert a.ask("2027 yılında brüt ciromuz nedir?").rows == [[210]]
    assert b.ask("2028 yılında brüt ciromuz nedir?").rows == [[100]]
    assert a.state.last_intent.year == 2027
    assert b.state.last_intent.year == 2028
    assert a.ask("Satışta olmayan kaç ürün var?").rows == [[1]]
    assert a.state.last_intent.metric == "product_count"
    assert a.state.last_intent.year is None
    assert b.state.last_intent.year == 2028
    a.reset()
    assert a.state.last_intent is None
    assert b.state.last_intent is not None


def test_omitted_or_accidental_null_preserves_filter():
    state = ConversationState(last_intent=QueryIntent(action="query",metric="gross_revenue",year=2027,category="Atölye"))
    decision = TurnDecision.model_validate({"mode":"follow_up","patch":{"metric":"net_revenue","category":None}})
    intent = merge_intent(state, decision, "Peki net ciro?")
    assert intent.category == "Atölye"
    assert intent.year == 2027
    assert intent.metric == "net_revenue"


def test_no_arbitrary_sql_in_patch():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        TurnDecision.model_validate({"mode":"follow_up","patch":{"sql":"DELETE FROM products"}})


def test_ranked_top_two_even_when_model_omits_group(small_db):
    provider = FakeProvider({"action":"query","metric":"units_sold"})
    result = AnalyticsEngine(provider, small_db).ask(
        "2027 yılında satış adedi açısından listenin ilk iki sırasında hangi ürünler var?"
    )
    assert result.rows == [["Testere",2],["Cetvel",1]]
    assert result.intent.limit == 2
    assert result.intent.group_by == ["product"]


def test_return_date_not_order_date(small_db):
    provider = FakeProvider()
    result = AnalyticsEngine(provider, small_db).ask(
        "2028 yılında toplam kaç adet ürün iade edildi?"
    )
    assert result.rows == [[1]]
    assert "return_date" in result.sql
    assert len(provider.calls) == 0


def test_pending_period_followup_does_not_reask(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    first = session.ask("Bu ayki cirom nedir?")
    assert first.action == "clarify"
    assert session.state.pending.draft.metric == "gross_revenue"
    assert "period" in session.state.pending.missing
    second = session.ask("Şubat 2027")
    assert second.rows == [[20]]
    assert session.state.pending is None
    assert session.state.last_intent.month == 2
    assert len(provider.calls) == 0


def test_rank_clarification_slot_order(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("En iyi ürünümüz hangisi?").action == "clarify"
    assert session.state.pending.missing == ("metric",)
    # Date first, metric second: the draft must keep the date and ranking.
    assert session.ask("2027 yılı").action == "clarify"
    assert session.state.pending.draft.year == 2027
    result = session.ask("Satış adedine göre")
    assert result.rows == [["Testere",2]]
    assert result.intent.sort == "metric_desc"
    assert result.intent.limit == 1
    assert session.state.pending is None
    assert not provider.calls


def test_flat_relation_validates_and_preserves_scope(small_db):
    provider = FakeProvider({"relation":"continue","city":"Ankara","group_by":[],"sort":"none"})
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("2027 yılında brüt ciromuz nedir?").rows == [[210]]
    result = session.ask("Ankara ile sınırlı tutabilir misin?")
    assert result.rows == [[210]]
    assert result.intent.city == "Ankara"
    assert result.intent.year == 2027
    assert len(provider.calls) == 1


def test_relative_followup_preserves_metric(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("2027 yılında net ciromuz nedir?").rows == [[160]]
    assert session.ask("Peki bu ay?").action == "clarify"
    assert session.state.pending.draft.metric == "net_revenue"
    assert session.ask("2027 Şubat").rows == [[-30]]
    assert session.state.last_intent.metric == "net_revenue"
    assert not provider.calls


def test_unknown_scope_does_not_become_unfiltered_query():
    from src.conversation import PendingClarification
    pending = PendingClarification("Belirli bir segmentin cirosu", "Hangi segment?")
    state = ConversationState(pending=pending)
    from src.conversation import deterministic_update
    decision = deterministic_update("2027 Şubat", state)
    assert decision.mode == "complete_pending"
    with pytest.raises(ValueError):
        merge_intent(state, decision, "2027 Şubat")


def test_bad_llm_transition_is_rejected_without_sql(small_db):
    provider = FakeProvider({"relation":"complete_pending", "metric":"net_revenue"})
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("2027 yılında brüt ciromuz nedir?").rows == [[210]]
    result = session.ask("Bunu bir başka hesaplamayla inceleyelim")
    assert result.action == "clarify"
    assert result.sql is None
    assert session.state.last_intent.metric == "gross_revenue"


def test_greeting_preserves_state(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("2027 yılında brüt ciromuz nedir?").rows == [[210]]
    before = session.state.to_context()
    assert session.ask("Naber?").action == "greeting"
    assert before == session.state.to_context()


# Real UI regressions, tested with the existing synthetic fixture and no LLM.
def test_inflected_month_fragment_and_month_ranking(small_db):
    provider = FakeProvider()
    session = ConversationSession(AnalyticsEngine(provider, small_db), provider)
    assert session.ask("2027 yılında brüt ciromuz nedir?").rows == [[210]]
    assert session.ask("Peki neti?").rows == [[160]]
    assert session.ask("Sadece şubattaki?").rows == [[-30]]
    assert session.state.last_intent.month == 2
    result = session.ask("En yüksek hangi ayda?")
    assert result.rows == [["2027-01", 190]]
    intent = session.state.last_intent
    assert intent.metric == "net_revenue"
    assert intent.year == 2027 and intent.month is None
    assert intent.group_by == ["month"] and intent.limit == 1
    assert intent.sort == "metric_desc"
    assert session.ask("Hangi ayda en düşüktü?").rows == [["2027-02", -30]]
    assert not provider.calls


def test_month_rank_preserves_non_temporal_scope():
    from src.conversation import deterministic_update
    previous = QueryIntent(
        action="query", metric="net_revenue", year=2027, month=6,
        city="Ankara", category="Atölye", include_descendants=True,
    )
    state = ConversationState(last_intent=previous)
    q = "Peki hangi ayda en yüksekti?"
    decision = deterministic_update(q, state)
    assert decision.clear_month
    merged = merge_intent(state, decision, q)
    assert merged.year == 2027 and merged.month is None
    assert merged.metric == "net_revenue"
    assert merged.city == "Ankara" and merged.category == "Atölye"
    assert merged.include_descendants is True
    assert merged.group_by == ["month"] and merged.limit == 1
    assert merged.sort == "metric_desc"


def test_colloquial_month_fragment_does_not_drop_other_scope():
    from src.conversation import _date_slots
    assert _date_slots("sadece marttaki?").get("month") == 3
    assert _date_slots("sadece marttaki Ankara müşterileri") is None


def test_unverified_month_clear_rejected():
    from src.conversation import IntentPatch
    previous = QueryIntent(action="query", metric="gross_revenue", year=2027,month=4)
    state = ConversationState(last_intent=previous)
    bad = TurnDecision(mode="follow_up",patch=IntentPatch(metric="net_revenue"),clear_month=True)
    with pytest.raises(ValueError):
        merge_intent(state, bad, "Peki neti?")
