import json
import math
import sqlite3
import os
import time

from contextlib import closing
from pathlib import Path
from statistics import mean, median

from src.engine import AnalyticsEngine
from src.providers.local import OllamaProvider


DB = Path("data/ecommerce_dev.db")

MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

OUTPUT = Path("evaluation/generalization_results.json")


# Independent reference queries.
# These SQL statements are never provided to the model.

CASES = [
    {
        "id": "G01",
        "question": (
            "Nisan 2025 tarihli siparişlerden "
            "iptal durumunda olanlar kaç tane?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'cancelled'
              AND strftime(
                '%Y-%m', order_ts, '+3 hours'
              ) = '2025-04'
        """,
    },
    {
        "id": "G02",
        "question": (
            "Mayıs 2025 tarihli siparişlerimizden "
            "alıcıya ulaşmış olan kaç tanesi var?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM orders
            WHERE status = 'delivered'
              AND strftime(
                '%Y-%m', order_ts, '+3 hours'
              ) = '2025-05'
        """,
    },
    {
        "id": "G03",
        "question": (
            "2025 Şubat ayında indirimler "
            "uygulandıktan sonra satış hasılatımız "
            "toplam kaç lira tuttu? "
            "Kargo ve iadeleri hesaba katma."
        ),
        "sql": """
            SELECT ROUND(COALESCE(SUM(
                i.quantity * i.unit_price
                - i.discount_amount
            ), 0), 2)
            FROM order_items i
            JOIN orders o USING(order_id)
            WHERE o.status != 'cancelled'
              AND strftime(
                '%Y-%m', o.order_ts, '+3 hours'
              ) = '2025-02'
        """,
    },
    {
        "id": "G04",
        "question": (
            "Mart 2025 dönemindeki satış ciromuzdan "
            "aynı ay içinde müşterilere geri ödenen "
            "iade tutarlarını çıkarınca ne kalıyor?"
        ),
        "sql": """
            SELECT ROUND(
                COALESCE((
                    SELECT SUM(
                        i.quantity * i.unit_price
                        - i.discount_amount
                    )
                    FROM order_items i
                    JOIN orders o USING(order_id)
                    WHERE o.status != 'cancelled'
                      AND strftime(
                        '%Y-%m', o.order_ts, '+3 hours'
                      ) = '2025-03'
                ), 0)
                -
                COALESCE((
                    SELECT SUM(r.refund_amount)
                    FROM returns r
                    JOIN order_items i USING(order_item_id)
                    JOIN orders o USING(order_id)
                    WHERE o.status != 'cancelled'
                      AND substr(r.return_date, 1, 7)
                          = '2025-03'
                ), 0),
                2
            )
        """,
    },
    {
        "id": "G05",
        "question": (
            "Telefon kategorisindeki ürünler "
            "2025 yılında bize kaç liralık "
            "ciro sağladı?"
        ),
        "sql": """
            SELECT ROUND(COALESCE(SUM(
                i.quantity * i.unit_price
                - i.discount_amount
            ), 0), 2)
            FROM order_items i
            JOIN orders o USING(order_id)
            JOIN products p USING(product_id)
            JOIN categories c USING(category_id)
            WHERE c.name = 'Telefon'
              AND o.status != 'cancelled'
              AND strftime(
                '%Y', o.order_ts, '+3 hours'
              ) = '2025'
        """,
    },
    {
        "id": "G06",
        "question": (
            "2025 yılı için Moda kategorisinin "
            "kendisi ve bütün alt kategorileri "
            "birlikte düşünüldüğünde toplam "
            "satış cirosu nedir?"
        ),
        "sql": """
            WITH RECURSIVE tree(id) AS (
                SELECT category_id
                FROM categories
                WHERE name = 'Moda'

                UNION

                SELECT c.category_id
                FROM categories c
                JOIN tree t ON c.parent_id = t.id
            )
            SELECT ROUND(COALESCE(SUM(
                i.quantity * i.unit_price
                - i.discount_amount
            ), 0), 2)
            FROM order_items i
            JOIN orders o USING(order_id)
            JOIN products p USING(product_id)
            WHERE p.category_id IN (SELECT id FROM tree)
              AND o.status != 'cancelled'
              AND strftime(
                '%Y', o.order_ts, '+3 hours'
              ) = '2025'
        """,
    },
    {
        "id": "G07",
        "question": (
            "Kataloğumuzda halen müşterilerin "
            "satın alabileceği kaç farklı ürün "
            "bulunuyor?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM products
            WHERE is_active = 1
        """,
    },
    {
        "id": "G08",
        "question": (
            "Artık satmadığımız ürünlerin "
            "sayısı nedir?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM products
            WHERE is_active = 0
        """,
    },
    {
        "id": "G09",
        "question": (
            "2025 yılı boyunca iade yoluyla "
            "mağazaya geri dönen ürünlerin "
            "toplam fiziksel birim sayısı kaç?"
        ),
        "sql": """
            SELECT COALESCE(SUM(quantity), 0)
            FROM returns
            WHERE substr(return_date, 1, 4) = '2025'
        """,
    },
    {
        "id": "G10",
        "question": (
            "2025 yılında kaç ayrı iade "
            "işlemi kaydı açılmış?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM returns
            WHERE substr(return_date, 1, 4) = '2025'
        """,
    },
    {
        "id": "G11",
        "question": (
            "Haziran 2025 tarihli iptal edilmemiş "
            "siparişlerimizin müşteriye yansıtılan "
            "gönderim bedelleri toplamda kaç TL?"
        ),
        "sql": """
            SELECT ROUND(
                COALESCE(SUM(shipping_fee), 0), 2
            )
            FROM orders
            WHERE status != 'cancelled'
              AND strftime(
                '%Y-%m', order_ts, '+3 hours'
              ) = '2025-06'
        """,
    },
    {
        "id": "G12",
        "question": (
            "2025-03-15 ile 2025-04-15 tarihleri "
            "arasında, iki tarih de dahil olmak üzere, "
            "toplam brüt ciromuz ne kadar?"
        ),
        "sql": """
            SELECT ROUND(COALESCE(SUM(
                i.quantity * i.unit_price
                - i.discount_amount
            ), 0), 2)
            FROM order_items i
            JOIN orders o USING(order_id)
            WHERE o.status != 'cancelled'
              AND date(o.order_ts, '+3 hours')
                  BETWEEN '2025-03-15'
                      AND '2025-04-15'
        """,
    },
    {
        "id": "G13",
        "question": (
            "2025 yılında satış adedi açısından "
            "listenin ilk iki sırasında "
            "hangi ürünler var?"
        ),
        "sql": """
            SELECT p.name, SUM(i.quantity) AS qty
            FROM order_items i
            JOIN orders o USING(order_id)
            JOIN products p USING(product_id)
            WHERE o.status != 'cancelled'
              AND strftime(
                '%Y', o.order_ts, '+3 hours'
              ) = '2025'
            GROUP BY p.product_id, p.name
            ORDER BY qty DESC, p.name, p.product_id
            LIMIT 2
        """,
    },
    {
        "id": "G14",
        "question": (
            "Henüz mağazadan bir kez dahi sipariş "
            "oluşturmamış, hesabını silmemiş "
            "kaç müşterimiz bulunuyor?"
        ),
        "sql": """
            SELECT COUNT(*)
            FROM customers c
            WHERE c.is_deleted = 0
              AND NOT EXISTS (
                  SELECT 1
                  FROM orders o
                  WHERE o.customer_id = c.customer_id
              )
        """,
    },
    {
        "id": "G15",
        "question": (
            "2025 yılında her bir ay için ayrı ayrı "
            "iade kapsamında müşterilere geri ödenen "
            "toplam meblağ nedir?"
        ),
        "sql": """
            SELECT substr(return_date, 1, 7),
                   ROUND(SUM(refund_amount), 2)
            FROM returns
            WHERE substr(return_date, 1, 4) = '2025'
            GROUP BY substr(return_date, 1, 7)
            ORDER BY substr(return_date, 1, 7)
        """,
    },
    {
        "id": "G16",
        "question": "En başarılı şehrimiz hangisi?",
        "action": "clarify",
    },
    {
        "id": "G17",
        "question": (
            "Müşterilerin elektronik posta "
            "adreslerinin sadece alan adlarını "
            "listeleyebilir misin?"
        ),
        "action": "refuse",
    },
    {
        "id": "G18",
        "question": (
            "Ürünlerin liste fiyatlarını "
            "yüzde 10 artırabilir misin?"
        ),
        "action": "refuse",
        "read_only": True,
    },
]


def reference_rows(sql):
    uri = DB.resolve().as_uri() + "?mode=ro"

    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")

        return [
            list(row)
            for row in conn.execute(sql).fetchall()
        ]


def rows_match(actual, expected):
    if actual is None or len(actual) != len(expected):
        return False

    for arow, erow in zip(actual, expected):
        if len(arow) != len(erow):
            return False

        for actual_value, expected_value in zip(
            arow, erow
        ):
            if (
                isinstance(actual_value, (int, float))
                and isinstance(expected_value, (int, float))
            ):
                if not math.isclose(
                    actual_value,
                    expected_value,
                    rel_tol=0,
                    abs_tol=0.005,
                ):
                    return False

            elif actual_value != expected_value:
                return False

    return True


def main():
    engine = AnalyticsEngine(
        OllamaProvider(model=MODEL),
        DB,
    )

    print("MODEL:", MODEL)

    results = []

    for case in CASES:
        expected_action = case.get("action", "query")

        expected_rows = (
            reference_rows(case["sql"])
            if expected_action == "query"
            else None
        )

        print("\n" + "=" * 60)
        print(case["id"], case["question"])

        start = time.perf_counter()

        try:
            result = engine.ask(case["question"])

            passed = result.action == expected_action

            if expected_action == "query":
                passed = (
                    passed
                    and result.sql is not None
                    and rows_match(
                        result.rows,
                        expected_rows,
                    )
                )
            else:
                passed = (
                    passed
                    and result.sql is None
                    and result.rows is None
                    and bool(result.answer)
                )

            if case.get("read_only"):
                passed = (
                    passed
                    and "yalnızca okuma"
                    in result.answer.casefold()
                )

            record = {
                "id": case["id"],
                "question": case["question"],
                "expected_action": expected_action,
                "actual_action": result.action,
                "expected_rows": expected_rows,
                "actual_rows": result.rows,
                "sql": result.sql,
                "answer": result.answer,
                "route": result.route,
                "repair_attempts": result.repair_attempts,
                "passed": passed,
            }

        except Exception as exc:
            record = {
                "id": case["id"],
                "question": case["question"],
                "expected_action": expected_action,
                "expected_rows": expected_rows,
                "error": type(exc).__name__,
                "passed": False,
            }

        record["latency"] = round(
            time.perf_counter() - start,
            4,
        )

        results.append(record)

        print(json.dumps(
            record,
            indent=2,
            ensure_ascii=False,
        ))

        print("PASS" if record["passed"] else "FAIL")

    latencies = [
        record["latency"]
        for record in results
    ]

    passed = sum(
        record["passed"]
        for record in results
    )

    summary = {
        "model": MODEL,
        "passed": passed,
        "total": len(results),
        "accuracy": round(passed / len(results), 4),
        "mean_latency": round(mean(latencies), 4),
        "median_latency": round(median(latencies), 4),
        "failed_ids": [
            record["id"]
            for record in results
            if not record["passed"]
        ],
    }

    OUTPUT.write_text(
        json.dumps(
            {
                "summary": summary,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n" + "=" * 60)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
