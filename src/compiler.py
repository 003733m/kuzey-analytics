from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from src.intent import QueryIntent


class UnsupportedIntent(Exception):
    pass


class ClarificationRequired(Exception):
    pass


@dataclass(frozen=True)
class CompiledQuery:
    sql: str
    params: tuple
    assumption: str | None


@dataclass(frozen=True)
class MetricSpec:
    source: str
    expression: str
    alias: str
    dimensions: frozenset
    time_kind: str | None = None
    exclude_cancelled: bool = False
    customer_count: bool = False
    no_orders: bool = False


TIME_DIMS = {"day", "month", "year"}

PRODUCT_DIMS = frozenset({
    "product", "category",
})

CUSTOMER_DIMS = frozenset({
    "customer", "city", *TIME_DIMS,
})

ITEM_DIMS = frozenset({
    "product", "category", "customer",
    "city", "status", "coupon", *TIME_DIMS,
})

RETURN_DIMS = ITEM_DIMS | {"return_reason"}


ITEMS = """
order_items oi
JOIN orders o ON oi.order_id = o.order_id
LEFT JOIN products p ON oi.product_id = p.product_id
LEFT JOIN categories cat ON p.category_id = cat.category_id
LEFT JOIN customers c ON o.customer_id = c.customer_id
"""

ORDERS = """
orders o
LEFT JOIN order_items oi ON o.order_id = oi.order_id
LEFT JOIN products p ON oi.product_id = p.product_id
LEFT JOIN categories cat ON p.category_id = cat.category_id
LEFT JOIN customers c ON o.customer_id = c.customer_id
"""

PRODUCTS = """
products p
LEFT JOIN categories cat ON p.category_id = cat.category_id
"""

RETURNS = "returns r JOIN " + ITEMS.replace(
    "order_items oi",
    "order_items oi ON r.order_item_id = oi.order_item_id",
    1,
)

GROSS = "oi.quantity * oi.unit_price - oi.discount_amount"


METRICS = {
    "gross_revenue": MetricSpec(
        ITEMS,
        f"ROUND(COALESCE(SUM({GROSS}), 0), 2)",
        "ciro", ITEM_DIMS, "order", True,
    ),

    "order_count": MetricSpec(
        ORDERS, "COUNT(DISTINCT o.order_id)",
        "siparis", ITEM_DIMS, "order",
    ),

    "order_item_count": MetricSpec(
        ITEMS, "COUNT(*)",
        "siparis_satiri", ITEM_DIMS, "order",
    ),

    "product_count": MetricSpec(
        PRODUCTS, "COUNT(DISTINCT p.product_id)",
        "urun", PRODUCT_DIMS,
    ),

    "average_list_price": MetricSpec(
        PRODUCTS, "ROUND(AVG(p.list_price), 2)",
        "ortalama_fiyat", PRODUCT_DIMS,
    ),

    "customer_count": MetricSpec(
        "customers c", "COUNT(DISTINCT c.customer_id)",
        "musteri", CUSTOMER_DIMS,
        "signup", customer_count=True,
    ),

    "customers_without_orders": MetricSpec(
        "customers c", "COUNT(DISTINCT c.customer_id)",
        "musteri", frozenset({"customer", "city"}),
        customer_count=True, no_orders=True,
    ),

    "units_sold": MetricSpec(
        ITEMS, "COALESCE(SUM(oi.quantity), 0)",
        "satilan_adet", ITEM_DIMS, "order", True,
    ),

    "total_discount": MetricSpec(
        ITEMS, "ROUND(COALESCE(SUM(oi.discount_amount), 0), 2)",
        "indirim", ITEM_DIMS, "order", True,
    ),

    "shipping_fee_total": MetricSpec(
        "orders o LEFT JOIN customers c "
        "ON o.customer_id = c.customer_id",
        "ROUND(COALESCE(SUM(o.shipping_fee), 0), 2)",
        "kargo_tutari",
        frozenset({
            "customer", "city", "status",
            "coupon", *TIME_DIMS,
        }),
        "order",
    ),

    "average_order_value": MetricSpec(
        ITEMS,
        f"ROUND(SUM({GROSS}) * 1.0 / "
        "NULLIF(COUNT(DISTINCT o.order_id), 0), 2)",
        "ortalama_siparis", ITEM_DIMS, "order", True,
    ),

    "return_count": MetricSpec(
        RETURNS, "COUNT(DISTINCT r.return_id)",
        "iade_sayisi", RETURN_DIMS, "return",
    ),

    "returned_quantity": MetricSpec(
        RETURNS, "COALESCE(SUM(r.quantity), 0)",
        "iade_adedi", RETURN_DIMS, "return",
    ),

    "refund_amount": MetricSpec(
        RETURNS, "ROUND(COALESCE(SUM(r.refund_amount), 0), 2)",
        "iade_tutari", RETURN_DIMS, "return",
    ),
}


DIMENSIONS = {
    "category": ("cat.name", "kategori"),
    "product": ("p.name", "urun_adi"),
    "city": ("c.city", "sehir"),
    "customer": ("c.full_name", "musteri_adi"),
    "status": ("o.status", "durum"),
    "coupon": ("o.coupon_code", "kupon"),
    "return_reason": ("r.reason", "iade_nedeni"),
}

FILTERS = {
    "product": ("product", "p.name"),
    "customer": ("customer", "c.full_name"),
    "city": ("city", "c.city"),
    "coupon_code": ("coupon", "o.coupon_code"),
    "return_reason": ("return_reason", "r.reason"),
}


def resolve_period(intent, reporting_years):
    assumptions = []

    year = intent.year
    month = intent.month

    if intent.date_from and intent.date_to:
        return (
            intent.date_from,
            intent.date_to + timedelta(days=1),
            assumptions,
        )

    if month is not None and year is None:
        if len(reporting_years) != 1:
            raise ClarificationRequired(
                "Hangi yılı kastediyorsunuz?"
            )

        year = int(reporting_years[0])

        assumptions.append(
            f"Raporlama yılı {year} olarak kabul edildi."
        )

    if year is None:
        return None, None, assumptions

    start = date(year, month or 1, 1)

    if month is None or month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)

    return start, end, assumptions


def utc_boundary(value):
    turkey = timezone(timedelta(hours=3))

    return datetime(
        value.year,
        value.month,
        value.day,
        tzinfo=turkey,
    ).astimezone(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def time_kind(spec, intent):
    if (
        spec.time_kind == "return"
        and intent.refund_basis == "order_cohort"
    ):
        return "order"

    return spec.time_kind


def dimension_sql(dimension, kind):
    if dimension not in TIME_DIMS:
        return DIMENSIONS[dimension]

    if kind == "order":
        value = "o.order_ts, '+3 hours'"
    elif kind == "return":
        value = "r.return_date"
    elif kind == "signup":
        value = "c.signup_date"
    else:
        raise UnsupportedIntent("Bu metrik zaman bazında gruplanamaz.")

    formats = {
        "day": ("%Y-%m-%d", "gun"),
        "month": ("%Y-%m", "ay"),
        "year": ("%Y", "yil"),
    }

    fmt, alias = formats[dimension]

    return f"strftime('{fmt}', {value})", alias


def build_where(intent, spec, start, end):
    predicates = []
    params = []

    kind = time_kind(spec, intent)

    if start is not None:
        if kind == "order":
            predicates.extend([
                "datetime(o.order_ts) >= ?",
                "datetime(o.order_ts) < ?",
            ])
            params.extend([
                utc_boundary(start),
                utc_boundary(end),
            ])
        elif kind in {"return", "signup"}:
            column = (
                "r.return_date"
                if kind == "return"
                else "c.signup_date"
            )

            predicates.extend([
                f"date({column}) >= ?",
                f"date({column}) < ?",
            ])
            params.extend([
                start.isoformat(),
                end.isoformat(),
            ])
        else:
            raise UnsupportedIntent(
                "Bu metrik tarih filtresini desteklemiyor."
            )

    if intent.status is not None:
        if "status" not in spec.dimensions:
            raise UnsupportedIntent(
                "Bu metrik sipariş durumu filtresini desteklemiyor."
            )

        if intent.status == "not_cancelled":
            predicates.append("o.status != 'cancelled'")
        else:
            predicates.append("o.status = ?")
            params.append(intent.status)

    elif spec.exclude_cancelled:
        predicates.append("o.status != 'cancelled'")

    if spec.customer_count and not intent.include_deleted_customers:
        predicates.append("c.is_deleted = 0")

    if spec.no_orders:
        predicates.append(
            "NOT EXISTS (SELECT 1 FROM orders x "
            "WHERE x.customer_id = c.customer_id)"
        )

    if intent.product_active is not None:
        if "product" not in spec.dimensions:
            raise UnsupportedIntent(
                "Bu metrik ürün durumuyla filtrelenemez."
            )

        predicates.append("p.is_active = ?")
        params.append(int(intent.product_active))

    if intent.category:
        if "category" not in spec.dimensions:
            raise UnsupportedIntent(
                "Bu metrik kategoriyle filtrelenemez."
            )

        if intent.include_descendants:
            predicates.append("""
                p.category_id IN (
                    WITH RECURSIVE subtree(category_id) AS (
                        SELECT category_id
                        FROM categories
                        WHERE name = ? COLLATE NOCASE

                        UNION

                        SELECT cat2.category_id
                        FROM categories cat2
                        JOIN subtree st
                          ON cat2.parent_id = st.category_id
                    )
                    SELECT category_id FROM subtree
                )
            """)
        else:
            predicates.append(
                "cat.name = ? COLLATE NOCASE"
            )

        params.append(intent.category)

    for field, (dimension, column) in FILTERS.items():
        value = getattr(intent, field)

        if value is None:
            continue

        if dimension not in spec.dimensions:
            raise UnsupportedIntent(
                f"Desteklenmeyen filtre: {field}"
            )

        predicates.append(f"{column} = ? COLLATE NOCASE")
        params.append(value)

    where = ""

    if predicates:
        where = " WHERE " + " AND ".join(predicates)

    return where, params


def compile_intent(intent: QueryIntent, reporting_years):
    if intent.action != "query":
        raise UnsupportedIntent("Sorgu niyeti gerekli.")

    start, end, assumptions = resolve_period(
        intent, reporting_years
    )

    if intent.metric == "net_revenue":
        return compile_net_revenue(
            intent, start, end, assumptions
        )

    spec = METRICS.get(intent.metric)

    if spec is None:
        raise UnsupportedIntent("Metrik desteklenmiyor.")

    if not set(intent.group_by).issubset(spec.dimensions):
        raise UnsupportedIntent(
            "Metrik ile gruplama boyutu uyumsuz."
        )

    dimensions = [
        dimension_sql(d, time_kind(spec, intent))
        for d in intent.group_by
    ]

    select = [
        f"{expression} AS {alias}"
        for expression, alias in dimensions
    ]

    select.append(f"{spec.expression} AS {spec.alias}")

    where, params = build_where(
        intent, spec, start, end
    )

    sql = (
        "SELECT " + ", ".join(select)
        + " FROM " + spec.source
        + where
    )

    sql = finish_sql(
        sql, intent, spec.alias, dimensions, params
    )

    if start is not None and spec.time_kind == "signup":
        assumptions.append(
            "Dönem, müşteri kayıt tarihine göre hesaplandı."
        )

    return CompiledQuery(
        sql,
        tuple(params),
        " ".join(assumptions) or None,
    )


def finish_sql(sql, intent, alias, dimensions, params):
    aliases = [name for _, name in dimensions]

    if aliases:
        sql += " GROUP BY " + ", ".join(aliases)

        if intent.sort == "metric_desc":
            order = [f"{alias} DESC", *aliases]
        elif intent.sort == "metric_asc":
            order = [f"{alias} ASC", *aliases]
        else:
            order = aliases

        sql += " ORDER BY " + ", ".join(order)

    if intent.limit is not None:
        sql += " LIMIT ?"
        params.append(intent.limit)

    return sql


def compile_net_revenue(intent, start, end, assumptions):
    gross_spec = METRICS["gross_revenue"]

    refund_spec = MetricSpec(
        RETURNS, "",
        "iade", ITEM_DIMS,
        "return", True,
    )

    if not set(intent.group_by).issubset(ITEM_DIMS):
        raise UnsupportedIntent(
            "Net ciro için desteklenmeyen boyut."
        )

    parts = []
    params = []

    for spec, amount in [
        (gross_spec, GROSS),
        (refund_spec, "-r.refund_amount"),
    ]:
        dimensions = [
            dimension_sql(d, time_kind(spec, intent))
            for d in intent.group_by
        ]

        fields = [
            f"{expression} AS {alias}"
            for expression, alias in dimensions
        ]

        fields.append(f"{amount} AS amount")

        where, branch_params = build_where(
            intent, spec, start, end
        )

        parts.append(
            "SELECT " + ", ".join(fields)
            + " FROM " + spec.source
            + where
        )

        params.extend(branch_params)

    aliases = [
        alias for _, alias in dimensions
    ]

    fields = aliases + [
        "ROUND(COALESCE(SUM(amount), 0), 2) AS net_ciro"
    ]

    sql = (
        "SELECT " + ", ".join(fields)
        + " FROM ("
        + " UNION ALL ".join(parts)
        + ") AS revenue_flows"
    )

    sql = finish_sql(
        sql, intent, "net_ciro", dimensions, params
    )

    if start is not None:
        if intent.refund_basis == "return_date":
            assumptions.append(
                "İadeler, ilgili dönemdeki iade tarihine göre düşüldü."
            )
        else:
            assumptions.append(
                "İadeler, ilgili dönemde verilen siparişlere göre düşüldü."
            )

    return CompiledQuery(
        sql,
        tuple(params),
        " ".join(assumptions) or None,
    )
