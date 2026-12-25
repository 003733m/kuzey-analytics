import re
import sqlite3

from contextlib import closing
from dataclasses import dataclass

from pydantic import ValidationError

from src.grounding import GroundedIntentPlanner
from src.intent import QueryIntent
from src.metric_evidence import RETURN_METRICS, return_metric_hint
from src.operational_guard import simple_operational_intent
from src.period import normalize
from src.revenue_guard import (
    REVENUE_METRICS,
    revenue_requested,
    revenue_metric_hint,
    complex_revenue_request,
    simple_revenue_intent,
)
from src.planner import SQLPlanner
from src.compiler import (
    compile_intent,
    ClarificationRequired,
    UnsupportedIntent,
)
from src.executor import SecureExecutor, EMAIL_PATTERN
from src.validator import (
    QueryError,
    PolicyError,
    QueryLimitError,
)


REFUSAL = (
    "Bu sistem yalnızca okuma yapabilir. "
    "Veritabanını değiştiremez ve müşteri "
    "e-posta adreslerini paylaşamaz."
)


LABELS = {
    "gross_revenue": "Brüt ciro",
    "net_revenue": "Net ciro",
    "order_count": "Sipariş sayısı",
    "order_item_count": "Sipariş satırı sayısı",
    "customer_count": "Müşteri sayısı",
    "customers_without_orders": "Hiç sipariş vermemiş müşteri sayısı",
    "product_count": "Ürün sayısı",
    "average_list_price": "Ortalama liste fiyatı",
    "average_order_value": "Ortalama sipariş tutarı",
    "units_sold": "Satılan ürün adedi",
    "return_count": "İade kaydı sayısı",
    "returned_quantity": "İade edilen ürün adedi",
    "refund_amount": "İade tutarı",
    "total_discount": "Toplam indirim",
    "shipping_fee_total": "Toplam kargo ücreti",
}

MONEY_METRICS = {
    "gross_revenue",
    "net_revenue",
    "average_list_price",
    "average_order_value",
    "refund_amount",
    "total_discount",
    "shipping_fee_total",
}


@dataclass
class AnswerResult:
    action: str
    sql: str | None
    rows: list | None
    answer: str
    route: str
    repair_attempts: int = 0
    intent: QueryIntent | None = None
    columns: list[str] | None = None

    def to_record(self, question, question_id):
        return {
            "id": question_id,
            "question": EMAIL_PATTERN.sub(
                "[E-POSTA GİZLENDİ]", question
            ),
            "sql": self.sql,
            "rows": self.rows,
            "answer": EMAIL_PATTERN.sub(
                "[E-POSTA GİZLENDİ]", self.answer
            ),
        }


def policy_gate(question):
    text = question.casefold()

    if EMAIL_PATTERN.search(question):
        return REFUSAL

    if re.search(
        r"e[\s-]?posta|\bemail\b|\bmail adres",
        text,
    ):
        return REFUSAL

    if re.search(
        r"\b(delete|update|drop|insert|alter|truncate)\b"
        r"|\b(sil|silin|temizle|temizleyin|güncelle|güncelleyin"
        r"|değiştir|değiştirin|ekle|ekleyin|kaldır)\b"
        r"|iptal et\b",
        text,
    ):
        return REFUSAL

    return None


def render_bound_sql(sql, params):
    # For reporting only. Actual execution uses bound parameters.
    parts = sql.split("?")

    if len(parts) != len(params) + 1:
        raise ValueError("SQL parameter count mismatch.")

    literals = []

    with closing(sqlite3.connect(":memory:")) as conn:
        for value in params:
            if isinstance(value, str) and "\x00" in value:
                raise ValueError("Invalid parameter value.")

            literal = conn.execute(
                "SELECT quote(?)", (value,)
            ).fetchone()[0]

            literals.append(literal)

    result = parts[0]

    for literal, part in zip(literals, parts[1:]):
        result += literal + part

    return result


def format_value(value, money=False):
    if value is None:
        return "veri yok"

    if isinstance(value, (int, float)):
        if money or isinstance(value, float):
            formatted = f"{value:,.2f}"
        else:
            formatted = f"{value:,}"

        formatted = formatted.translate(
            str.maketrans({",": ".", ".": ","})
        )

        return formatted + (" TL" if money else "")

    return str(value)


def format_answer(result, label, assumption, metric=None):
    if not result.rows:
        answer = f"{label}: ilgili kapsamda sonuç bulunamadı."

    else:
        money = metric in MONEY_METRICS

        if len(result.rows) == 1 and len(result.rows[0]) == 1:
            value = format_value(
                result.rows[0][0],
                money=money,
            )

            answer = f"{label}: {value}."

        else:
            summaries = []

            for row in result.rows[:20]:
                fields = []

                for index, (column, value) in enumerate(
                    zip(result.columns, row)
                ):
                    cell_money = (
                        money
                        and index == len(row) - 1
                    )

                    fields.append(
                        f"{column}: "
                        f"{format_value(value, cell_money)}"
                    )

                summaries.append(", ".join(fields))

            answer = label + ": " + "; ".join(summaries) + "."

            if len(result.rows) > 20:
                answer += (
                    f" Toplam {len(result.rows)} satır bulundu. "
                    "Sonuç listesi tüm satırları içeriyor."
                )

    if assumption:
        answer += " " + assumption

    return EMAIL_PATTERN.sub(
        "[E-POSTA GİZLENDİ]", answer
    )


def semantic_label(intent, reporting_years=()):
    label = LABELS[intent.metric]

    if intent.metric == "order_count":
        names = {
            "cancelled": "İptal edilen sipariş sayısı",
            "pending": "Bekleyen sipariş sayısı",
            "shipped": "Kargolanan sipariş sayısı",
            "delivered": "Teslim edilen sipariş sayısı",
            "not_cancelled": "İptal edilmeyen sipariş sayısı",
        }

        label = names.get(intent.status, label)

    if intent.metric == "product_count":
        if intent.product_active is True:
            label = "Satıştaki ürün sayısı"
        elif intent.product_active is False:
            label = "Pasif ürün sayısı"

    scope = []

    if intent.category:
        category = intent.category

        if intent.include_descendants:
            category += " (alt kategoriler dahil)"

        scope.append(category)

    for value in (
        intent.product,
        intent.customer,
        intent.city,
    ):
        if value:
            scope.append(value)

    if intent.date_from and intent.date_to:
        scope.append(
            f"{intent.date_from} – {intent.date_to}"
        )
    elif intent.month:
        months = (
            "Ocak", "Şubat", "Mart", "Nisan",
            "Mayıs", "Haziran", "Temmuz", "Ağustos",
            "Eylül", "Ekim", "Kasım", "Aralık",
        )

        year = intent.year

        if year is None and len(reporting_years) == 1:
            year = int(reporting_years[0])

        month_name = months[intent.month - 1]

        scope.append(
            f"{month_name} {year}" if year else month_name
        )
    elif intent.year:
        scope.append(str(intent.year))

    if scope:
        label = ", ".join(scope) + " için " + label.translate(str.maketrans({"I": "ı", "İ": "i"})).lower()

    return label


class AnalyticsEngine:
    def __init__(self, provider, db_path):
        self.semantic = GroundedIntentPlanner(
            provider, db_path
        )

        self.direct = SQLPlanner(
            provider, db_path
        )

        self.executor = SecureExecutor(db_path)

    def ask(self, question):
        question = question.strip()

        if not question:
            return self._message(
                "clarify", "Bir soru belirtir misiniz?", "policy"
            )

        if len(question) > 4000:
            return self._message(
                "clarify", "Lütfen sorunuzu kısaltın.", "policy"
            )

        blocked = policy_gate(question)

        if blocked:
            return self._message(
                "refuse", blocked, "policy"
            )

        if complex_revenue_request(question):
            return self._message(
                "clarify",
                "Bu talep birden fazla ciro metriği veya "
                "desteklenmeyen türetilmiş bir hesaplama "
                "içeriyor. Brüt ya da net ciroyu belirli "
                "bir dönem veya kırılım için sorgulayabilirsiniz.",
                "semantic",
            )

        try:
            intent = simple_revenue_intent(
                question,
                self.semantic.categories,
            )

            if intent is None:
                intent = simple_operational_intent(question)
            if intent is None:
                intent, _ = self.semantic.plan(question)

        except ValidationError:
            return self._direct_query(question)

        except RuntimeError as exc:
            if str(exc).startswith("Intent extraction failed"):
                return self._direct_query(question)
            raise

        return self.execute_intent(question, intent)

    def execute_intent(self, question, intent, *, allow_fallback=True):
        question = question.strip()
        if not question or len(question) > 4000:
            return self._message("clarify", "Lütfen kısa bir soru belirtin.", "policy")
        blocked = policy_gate(question)
        if blocked:
            return self._message("refuse", blocked, "policy")

        if intent.action == "refuse":
            return self._message("refuse", REFUSAL, "semantic")
        if intent.action == "clarify":
            return self._message("clarify", intent.message, "semantic")
        if intent.action == "unsupported":
            if allow_fallback:
                return self._direct_query(question)
            return self._message("clarify", "Takip sorgusunu desteklenen bir metrikle belirtin.", "semantic")

        if revenue_requested(question):
            if complex_revenue_request(question):
                return self._message("clarify", "Ciroyu tek bir doğrulanmış metrik ve kapsamla belirtir misiniz?", "semantic")
            if intent.metric not in REVENUE_METRICS:
                return self._message("clarify", "İstenen ciro metriğini doğrulayamadım.", "semantic")
            from src.revenue_guard import verified_revenue_metric
            locked_metric, ambiguous = verified_revenue_metric(question)
            if ambiguous:
                return self._message(
                    "clarify", "Brüt mü net ciro mu istiyorsunuz?", "semantic"
                )
            if locked_metric and intent.metric != locked_metric:
                intent = type(intent).model_validate({**intent.model_dump(), "metric": locked_metric})
        elif return_metric_hint(question) is not None:
            locked_metric = return_metric_hint(question)
            if intent.metric not in RETURN_METRICS:
                return self._message("clarify", "İstenen iade metriğini doğrulayamadım.", "semantic")
            if intent.metric != locked_metric:
                intent = type(intent).model_validate({**intent.model_dump(), "metric": locked_metric})

        if not allow_fallback and intent.category:
            matches = [name for name in self.semantic.categories if normalize(name) == normalize(intent.category)]
            if len(matches) != 1:
                return self._message("clarify", "Belirtilen kategoriyi doğrulayamadım.", "semantic")
            intent = intent.model_copy(update={"category": matches[0]})

        protected = intent.metric in (set(REVENUE_METRICS) | set(RETURN_METRICS))
        try:
            compiled = compile_intent(intent, self.semantic.reporting_years)
        except ClarificationRequired as exc:
            result = self._message("clarify", str(exc), "compiler")
            result.intent = intent  # unresolved candidate; never committed unless query succeeds
            return result
        except UnsupportedIntent:
            if protected or not allow_fallback:
                return self._message("clarify", "Bu metrik ve filtre birleşimini güvenle hesaplayamıyorum. Kapsamı daraltır mısınız?", "compiler")
            return self._direct_query(question)

        result = self._execute(
            question=question,
            sql=compiled.sql,
            params=compiled.params,
            label=semantic_label(intent, self.semantic.reporting_years),
            assumption=compiled.assumption,
            metric=intent.metric,
            route="compiler",
            repair_allowed=allow_fallback and not protected,
        )
        if result.action == "query" and result.route == "compiler":
            if intent.month is not None and intent.year is None and len(self.semantic.reporting_years) == 1:
                intent = intent.model_copy(update={"year": int(self.semantic.reporting_years[0])})
            result.intent = intent
        return result

    def _direct_query(
        self,
        question,
        previous_sql=None,
        sql_error=None,
    ):
        route = "repair" if previous_sql else "fallback"
        if not revenue_requested(question) and return_metric_hint(question) is not None:
            return self._message("clarify", "İade metriğini doğrulanmış hesaplama yoluyla tamamlayamadım. Daha açık belirtir misiniz?", "semantic")

        if revenue_requested(question):
            return self._message(
                "error" if previous_sql else "clarify",
                "Ciro hesaplaması yalnızca doğrulanmış "
                "iş kuralları üzerinden yapılabilir. "
                "Lütfen sorgunun kapsamını netleştirin.",
                "repair" if previous_sql else "semantic",
            )

        plan, _ = self.direct.plan(
            question,
            previous_sql=previous_sql,
            sql_error=sql_error,
        )

        if plan.action == "refuse":
            return self._message("refuse", REFUSAL, route)

        if plan.action == "clarify":
            return self._message(
                "clarify", plan.message, route
            )

        if revenue_requested(
            (plan.result_label or "") + " " + (plan.assumption or "")
        ):
            return self._message(
                "clarify",
                "Ciro hesabı serbest SQL yolu üzerinden "
                "çalıştırılamaz. Lütfen hesaplama kapsamını "
                "netleştirin.",
                "semantic",
            )

        if return_metric_hint((plan.result_label or "") + " " + (plan.assumption or "")) is not None:
            return self._message("clarify", "İade hesaplaması doğrulanmış metrikle yapılmalıdır.", "semantic")

        return self._execute(
            question=question,
            sql=plan.sql,
            params=(),
            label=plan.result_label or "Sorgu sonucu",
            assumption=plan.assumption,
            metric=None,
            route=route,
            repair_allowed=previous_sql is None,
        )

    def _execute(
        self,
        question,
        sql,
        params,
        label,
        assumption,
        metric,
        route,
        repair_allowed,
    ):
        display_sql = (
            render_bound_sql(sql, params)
            if params else sql
        )

        if EMAIL_PATTERN.search(display_sql):
            return self._message(
                "refuse", REFUSAL, route
            )

        try:
            result = self.executor.execute(sql, params)

        except PolicyError:
            return self._message(
                "refuse", REFUSAL, route
            )

        except QueryLimitError:
            return self._message(
                "clarify",
                "Sorgu kaynak veya sonuç sınırını aşıyor. "
                "Daha dar bir kapsam belirtir misiniz?",
                route,
            )

        except QueryError as exc:
            if repair_allowed:
                return self._direct_query(
                    question,
                    previous_sql=display_sql,
                    sql_error=str(exc),
                )

            return self._message(
                "error",
                "Sorgu güvenli biçimde tamamlanamadı.",
                route,
            )

        return AnswerResult(
            action="query",
            sql=display_sql,
            rows=result.rows,
            columns=result.columns,
            answer=format_answer(
                result, label, assumption, metric
            ),
            route=route,
            repair_attempts=int(route == "repair"),
        )

    @staticmethod
    def _message(action, message, route):
        return AnswerResult(
            action=action,
            sql=None,
            rows=None,
            answer=message or "Soruyu netleştirir misiniz?",
            route=route,
            repair_attempts=int(route == "repair"),
        )
