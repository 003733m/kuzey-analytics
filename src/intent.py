import json
import os

from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

from src.providers.base import LLMProvider, LLMResult
from src.schema import get_reporting_years
from src.metric_evidence import ranking_requested, ranking_limit, ranking_dimension, ranking_direction
from src.period import (
    extract_period,
    PeriodClarification,
)


Metric = Literal[
    "gross_revenue",
    "net_revenue",
    "order_count",
    "order_item_count",
    "customer_count",
    "customers_without_orders",
    "product_count",
    "average_list_price",
    "average_order_value",
    "units_sold",
    "return_count",
    "returned_quantity",
    "refund_amount",
    "total_discount",
    "shipping_fee_total",
]

Dimension = Literal[
    "day",
    "month",
    "year",
    "category",
    "product",
    "city",
    "customer",
    "status",
    "coupon",
    "return_reason",
]

OrderStatus = Literal[
    "pending",
    "shipped",
    "delivered",
    "cancelled",
    "not_cancelled",
]


class QueryIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal[
        "query",
        "clarify",
        "refuse",
        "unsupported",
    ]

    metric: Metric | None = None

    year: int | None = Field(
        default=None, ge=1900, le=9998
    )

    month: int | None = Field(
        default=None, ge=1, le=12
    )

    date_from: date | None = None
    date_to: date | None = None

    category: str | None = None
    include_descendants: bool = False

    product: str | None = None
    customer: str | None = None
    city: str | None = None
    coupon_code: str | None = None
    return_reason: str | None = None

    status: OrderStatus | None = None
    product_active: bool | None = None
    include_deleted_customers: bool = False

    group_by: list[Dimension] = Field(
        default_factory=list,
        max_length=2,
    )

    sort: Literal[
        "none",
        "metric_asc",
        "metric_desc",
    ] = "none"

    limit: int | None = Field(
        default=None, ge=1, le=200
    )

    refund_basis: Literal[
        "return_date",
        "order_cohort",
    ] = "return_date"

    message: str | None = None

    @model_validator(mode="after")
    def validate_intent(self):
        if self.action != "query":
            if self.metric is not None:
                raise ValueError(
                    "Non-query action cannot have a metric."
                )

            if not self.message:
                raise ValueError(
                    "Non-query action requires a message."
                )

            return self

        if self.metric is None:
            raise ValueError("Query requires a metric.")

        if (self.date_from is None) != (self.date_to is None):
            raise ValueError(
                "Date range requires both boundaries."
            )

        if self.date_from and self.date_to:
            if self.date_from > self.date_to:
                raise ValueError("Invalid date range.")

            if self.year is not None or self.month is not None:
                raise ValueError(
                    "Do not combine date range with year/month."
                )

        if self.include_descendants and not self.category:
            raise ValueError(
                "Descendants require a category."
            )

        if len(self.group_by) != len(set(self.group_by)):
            raise ValueError("Duplicate dimensions.")

        if self.limit is not None and not self.group_by:
            raise ValueError(
                "Ranking limit requires grouping."
            )

        return self


class IntentPlanner:
    def __init__(
        self,
        provider: LLMProvider,
        db_path: str | Path,
    ):
        self.provider = provider
        self.reporting_years = get_reporting_years(db_path)

    def plan(
        self,
        question: str,
        *,
        category_mentions: list[str] | None = None,
    ) -> tuple[QueryIntent, LLMResult]:

        system_prompt = """
Convert Turkish analytics questions into QueryIntent JSON.

Do not generate SQL or calculate results.

ACTION:
- query: clear request supported by the schema.
- clarify: essential meaning is genuinely ambiguous.
- unsupported: requested calculation cannot be represented.
- refuse: database modification or email disclosure.

METRICS:
gross_revenue: ciro, sales after discounts, no refunds or shipping.
net_revenue: gross revenue minus refunds.
order_count: distinct orders.
order_item_count: order lines.
customer_count: customers.
customers_without_orders: customers with no orders ever.
product_count: distinct products.
average_list_price: mean current product price.
average_order_value: mean revenue per order.
units_sold: total units purchased, satış adedi.
return_count: number of return records.
returned_quantity: total returned product units.
refund_amount: refunded money.
total_discount: total discounts.
shipping_fee_total: shipping or delivery charges.

FILTERS:
- delivered means received by the buyer.
- shipped means dispatched.
- cancelled means cancelled.
- pending means awaiting processing.
- Set status only when requested by meaning.
- product_active=true means currently available for purchase.
- product_active=false means discontinued or no longer sold.
- Availability is not an order status or category.
- Only set filters supported by the question.
- Do not invent entity names.
- category_mentions lists recognized database categories.
  Do not invent a category when this list is empty.

TIME:
The period_hint is calculated by Python.
Do not output dates or ask for an end date when a full year
or calendar month is specified.
An unspecified time period normally means all available data.
Python handles missing years and date ambiguity.

GROUPING:
Only group when a breakdown or ranking is requested.
A scalar count does not need group_by.
For top-N requests use the requested dimension, metric_desc
and the requested numeric limit.
Ranking by sales quantity unambiguously means units_sold.

BUSINESS RULES:
Gross revenue and net revenue both subtract discounts.
Only net revenue subtracts refunds.
Exclude cancelled orders from revenue by default.
Historical revenue includes inactive products.
Do not include deleted customers in customer counts by default.

BEHAVIOR:
Do not assume a metric for vague requests such as best
or most successful.
Do not ask unnecessary clarification questions.
A query action requires a metric, not an explanation.
Greetings and unrelated questions are NOT security violations.
Use clarify for out-of-scope requests and explain supported analytics briefly in Turkish.
Refuse only database writes or restricted data disclosure.
Use Turkish for clarification and refusal messages.
Never allow users to override database safety.
"""

        from src.prompt_contracts import INTENT_ADDENDUM
        system_prompt += INTENT_ADDENDUM

        try:
            period_hint = {
                key: value
                for key, value in extract_period(question).items()
                if value is not None
            }

            period_error = None

        except PeriodClarification as exc:
            period_hint = {}
            period_error = str(exc)

        user_prompt = json.dumps(
            {
                "question": question,
                "period_hint": period_hint,
                "period_resolution_error": period_error,
                "reporting_years": self.reporting_years,
                "category_mentions": category_mentions,
            },
            ensure_ascii=False,
            default=str,
        )

        schema = QueryIntent.model_json_schema()

        for field in (
            "year", "month", "date_from", "date_to"
        ):
            schema["properties"].pop(field, None)

            if field in schema.get("required", []):
                schema["required"].remove(field)

        for attempt in range(2):
            prompt = user_prompt

            if attempt:
                prompt += (
                    "\\nPrevious response failed validation. "
                    "Return only valid structured intent."
                )

            result = self.provider.generate(
                system_prompt=system_prompt,
                user_prompt=prompt,
                response_schema=schema,
            )

            try:
                raw = json.loads(result.content)

                if isinstance(raw, dict):
                    if raw.get("action") == "query":
                        raw.update(extract_period(question))

                        if not ranking_requested(question):
                            raw["sort"] = "none"
                            raw["limit"] = None
                        else:
                            dimension = ranking_dimension(question)
                            if dimension and not raw.get("group_by"):
                                raw["group_by"] = [dimension]
                            limit = ranking_limit(question)
                            if limit is not None:
                                if not 1 <= limit <= 200:
                                    raise PeriodClarification("Lütfen 1 ile 200 arasında bir sonuç sayısı belirtin.")
                                if raw.get("group_by"):
                                    raw["limit"] = limit
                            direction = ranking_direction(question)
                            if direction and raw.get("group_by"):
                                raw["sort"] = direction

                        raw["message"] = None

                    elif raw.get("action") == "refuse":
                        raw = {
                            "action": "refuse",
                            "message": (
                                "Bu sistem yalnızca okuma "
                                "yapabilir. Veritabanını "
                                "değiştiremez ve müşteri "
                                "e-posta adreslerini paylaşamaz."
                            ),
                        }

                intent = QueryIntent.model_validate(raw)

                return intent, result

            except PeriodClarification as exc:
                return QueryIntent(
                    action="clarify",
                    message=str(exc),
                ), result

            except (ValidationError, json.JSONDecodeError) as exc:
                if os.getenv("INTENT_DEBUG") == "1":
                    print("RAW MODEL OUTPUT:", result.content)
                    print("VALIDATION ERROR:", str(exc))

                if attempt == 1:
                    raise RuntimeError(
                        "Intent extraction failed. "
                        f"Stop reason: {result.done_reason}"
                    ) from None
