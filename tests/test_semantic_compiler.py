from hashlib import sha256

import pytest

from evaluation.synthetic_fixture import make_database
from src.intent import QueryIntent
from src.compiler import (
    compile_intent,
    ClarificationRequired,
)
from src.executor import SecureExecutor
from src.schema import get_reporting_years


@pytest.fixture
def synthetic_db(tmp_path):
    return make_database(tmp_path / "synthetic.db")


@pytest.mark.parametrize(
    "fields, expected",
    [
        (
            {"metric": "gross_revenue", "year": 2027},
            [[420]],
        ),
        (
            {"metric": "net_revenue", "year": 2027},
            [[270]],
        ),
        (
            {
                "metric": "net_revenue",
                "year": 2027,
                "refund_basis": "order_cohort",
            },
            [[260]],
        ),
        (
            {"metric": "order_count", "year": 2027},
            [[4]],
        ),
        (
            {
                "metric": "order_count",
                "year": 2027,
                "month": 4,
                "status": "cancelled",
            },
            [[1]],
        ),
        (
            {
                "metric": "customer_count",
            },
            [[3]],
        ),
        (
            {
                "metric": "customers_without_orders",
            },
            [[1]],
        ),
        (
            {
                "metric": "product_count",
                "product_active": True,
            },
            [[2]],
        ),
        (
            {
                "metric": "product_count",
                "product_active": False,
            },
            [[1]],
        ),
        (
            {
                "metric": "gross_revenue",
                "year": 2027,
                "category": "Atölye",
            },
            [[100]],
        ),
        (
            {
                "metric": "gross_revenue",
                "year": 2027,
                "category": "Atölye",
                "include_descendants": True,
            },
            [[420]],
        ),
        (
            {
                "metric": "gross_revenue",
                "year": 2027,
                "product_active": False,
            },
            [[320]],
        ),
        (
            {
                "metric": "returned_quantity",
                "year": 2027,
            },
            [[4]],
        ),
        (
            {
                "metric": "return_count",
                "year": 2027,
            },
            [[3]],
        ),
        (
            {
                "metric": "shipping_fee_total",
                "year": 2027,
                "status": "not_cancelled",
            },
            [[50]],
        ),
        (
            {
                "metric": "gross_revenue",
                "year": 2027,
                "group_by": ["month"],
            },
            [
                ["2027-01", 290],
                ["2027-12", 130],
            ],
        ),
        (
            {
                "metric": "net_revenue",
                "year": 2027,
                "group_by": ["month"],
            },
            [
                ["2027-01", 160],
                ["2027-02", -20],
                ["2027-12", 130],
            ],
        ),
        (
            {
                "metric": "units_sold",
                "year": 2027,
                "group_by": ["product"],
                "sort": "metric_desc",
                "limit": 2,
            },
            [
                ["Testere", 5],
                ["Masa", 2],
            ],
        ),
    ],
)
def test_business_rules(synthetic_db, fields, expected):
    intent = QueryIntent(action="query", **fields)

    compiled = compile_intent(
        intent,
        get_reporting_years(synthetic_db),
    )

    result = SecureExecutor(synthetic_db).execute(
        compiled.sql,
        compiled.params,
    )

    assert result.rows == expected


def test_ambiguous_year(synthetic_db):
    intent = QueryIntent(
        action="query",
        metric="order_count",
        month=4,
        status="cancelled",
    )

    with pytest.raises(ClarificationRequired):
        compile_intent(
            intent,
            get_reporting_years(synthetic_db),
        )


def test_parameter_binding(synthetic_db):
    before = sha256(synthetic_db.read_bytes()).hexdigest()

    suspicious_value = "Atölye' OR 1=1 --"

    intent = QueryIntent(
        action="query",
        metric="gross_revenue",
        category=suspicious_value,
        year=2027,
    )

    compiled = compile_intent(
        intent,
        get_reporting_years(synthetic_db),
    )

    assert suspicious_value not in compiled.sql
    assert suspicious_value in compiled.params

    result = SecureExecutor(synthetic_db).execute(
        compiled.sql,
        compiled.params,
    )

    assert result.rows == [[0]]

    after = sha256(synthetic_db.read_bytes()).hexdigest()

    assert before == after
