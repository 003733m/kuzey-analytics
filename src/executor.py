import re
import sqlite3
import time

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from src.validator import (
    validate_sql,
    QueryError,
    PolicyError,
    QueryLimitError,
)


ALLOWED_COLUMNS = {
    "categories": {
        "category_id", "name", "parent_id"
    },
    "customers": {
        "customer_id", "full_name", "city",
        "signup_date", "is_deleted"
    },
    "products": {
        "product_id", "name", "category_id",
        "list_price", "is_active", "description"
    },
    "orders": {
        "order_id", "customer_id", "order_ts",
        "status", "coupon_code", "shipping_fee"
    },
    "order_items": {
        "order_item_id", "order_id", "product_id",
        "quantity", "unit_price", "discount_amount"
    },
    "returns": {
        "return_id", "order_item_id", "return_date",
        "quantity", "reason", "refund_amount"
    },
}


ALLOWED_FUNCTIONS = {
    "count", "sum", "avg", "min", "max", "total",
    "round", "abs", "coalesce", "ifnull", "nullif",
    "date", "datetime", "strftime", "julianday",
    "unixepoch", "lower", "upper", "length", "substr",
    "substring", "trim", "ltrim", "rtrim",
    "replace", "instr", "like", "glob",
    "row_number", "rank", "dense_rank",
    "lag", "lead", "group_concat", "typeof",
}


EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    latency_seconds: float


class SecureExecutor:
    def __init__(
        self,
        db_path: str | Path,
        max_rows: int = 200,
        timeout_seconds: float = 2.0,
        max_output_bytes: int = 256_000,
    ):
        self.db_path = Path(db_path).resolve()
        self.max_rows = max_rows
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = max_output_bytes

    def execute(self, sql: str, params: tuple = ()) -> QueryResult:
        validate_sql(sql)

        start = time.perf_counter()
        deadline = time.monotonic() + self.timeout_seconds
        blocked = False
        timed_out = False

        def authorize(action, arg1, arg2, database, source):
            nonlocal blocked

            if action in (
                sqlite3.SQLITE_SELECT,
                sqlite3.SQLITE_RECURSIVE,
            ):
                return sqlite3.SQLITE_OK

            if action == sqlite3.SQLITE_READ:
                table = (arg1 or "").lower()
                column = (arg2 or "").lower()

                if table in ALLOWED_COLUMNS:
                    # SQLite can omit the database name
                    # for COUNT(*) and similar reads.
                    if column == "" and database in (None, "main"):
                        return sqlite3.SQLITE_OK

                    if (
                        database == "main"
                        and column in ALLOWED_COLUMNS[table]
                    ):
                        return sqlite3.SQLITE_OK

            if action == sqlite3.SQLITE_FUNCTION:
                function = (arg2 or "").lower()

                if function in ALLOWED_FUNCTIONS:
                    return sqlite3.SQLITE_OK

            blocked = True
            return sqlite3.SQLITE_DENY

        def progress_handler():
            nonlocal timed_out

            if time.monotonic() >= deadline:
                timed_out = True
                return 1

            return 0

        uri = self.db_path.as_uri() + "?mode=ro"

        try:
            with closing(
                sqlite3.connect(uri, uri=True, timeout=1.0)
            ) as conn:

                conn.execute("PRAGMA query_only = ON")
                conn.execute("PRAGMA trusted_schema = OFF")

                conn.setlimit(
                    sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000
                )

                conn.setlimit(
                    sqlite3.SQLITE_LIMIT_SQL_LENGTH, 16_000
                )

                conn.set_authorizer(authorize)
                conn.set_progress_handler(progress_handler, 1000)

                cursor = conn.execute(sql, params)

                if cursor.description is None:
                    raise PolicyError(
                        "Query did not return a result set."
                    )

                columns = [
                    item[0] for item in cursor.description
                ]

                if any(EMAIL_PATTERN.search(c) for c in columns):
                    raise PolicyError("Sensitive data detected.")

                rows = []
                output_bytes = 0

                for row in cursor:
                    if len(rows) >= self.max_rows:
                        raise QueryLimitError(
                            "Maximum result row count exceeded."
                        )

                    for value in row:
                        if isinstance(value, bytes):
                            raise PolicyError(
                                "Binary output is not allowed."
                            )

                        if isinstance(value, str):
                            if EMAIL_PATTERN.search(value):
                                raise PolicyError(
                                    "Sensitive data detected."
                                )

                        output_bytes += len(
                            str(value).encode("utf-8")
                        )

                    if output_bytes > self.max_output_bytes:
                        raise QueryLimitError(
                            "Maximum result size exceeded."
                        )

                    rows.append(list(row))

        except sqlite3.Error as exc:
            if blocked:
                raise PolicyError(
                    "Unauthorized database operation or access."
                ) from exc

            if timed_out:
                raise QueryLimitError(
                    "Query execution timed out."
                ) from exc

            raise QueryError(str(exc)) from exc

        return QueryResult(
            columns=columns,
            rows=rows,
            latency_seconds=time.perf_counter() - start,
        )
