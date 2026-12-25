import sqlite3

from contextlib import closing
from pathlib import Path

from src.executor import ALLOWED_COLUMNS, SecureExecutor


def get_schema(db_path: str | Path) -> str:
    path = Path(db_path).resolve()
    uri = path.as_uri() + "?mode=ro"

    tables = []

    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")

        for table, allowed_columns in ALLOWED_COLUMNS.items():
            metadata = conn.execute(
                """
                SELECT name, type, pk
                FROM pragma_table_info(?)
                ORDER BY cid
                """,
                (table,),
            ).fetchall()

            available = {row[0] for row in metadata}

            missing = allowed_columns - available

            if missing:
                raise ValueError(
                    f"Missing schema columns in {table}: {missing}"
                )

            columns = []

            for name, dtype, pk in metadata:
                if name not in allowed_columns:
                    continue

                dtype = dtype.upper()

                if dtype not in {"INTEGER", "REAL", "TEXT", "NUMERIC"}:
                    dtype = "UNKNOWN"

                primary_key = " PRIMARY KEY" if pk else ""

                columns.append(
                    f"{name} {dtype}{primary_key}"
                )

            foreign_keys = conn.execute(
                """
                SELECT "from", "table", "to"
                FROM pragma_foreign_key_list(?)
                """,
                (table,),
            ).fetchall()

            relationships = [
                f"{column} -> {target_table}.{target_column}"
                for column, target_table, target_column in foreign_keys
                if column in allowed_columns
                and target_column in ALLOWED_COLUMNS.get(
                    target_table, set()
                )
            ]

            block = (
                f"TABLE {table} (\n  "
                + ",\n  ".join(columns)
                + "\n)"
            )

            if relationships:
                block += (
                    "\nForeign keys: "
                    + "; ".join(relationships)
                )

            tables.append(block)

    return "\n\n".join(tables)


def get_reporting_years(db_path: str | Path) -> list[str]:
    result = SecureExecutor(db_path).execute(
        """
        SELECT DISTINCT
            strftime('%Y', order_ts, '+3 hours') AS year
        FROM orders
        ORDER BY year
        """
    )

    return [
        str(row[0])
        for row in result.rows
        if row[0] is not None
    ]
