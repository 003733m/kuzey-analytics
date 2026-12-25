import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError


class QueryError(Exception):
    pass


class PolicyError(QueryError):
    pass


class QueryLimitError(QueryError):
    pass


def validate_sql(sql: str) -> None:
    if not sql.strip():
        raise QueryError("Empty SQL query.")

    if len(sql.encode("utf-8")) > 16000:
        raise QueryLimitError("SQL query is too long.")

    try:
        statements = sqlglot.parse(sql, read="sqlite")
    except SqlglotError as exc:
        raise QueryError(f"Invalid SQL syntax: {exc}") from exc

    if len(statements) != 1:
        raise PolicyError("Only one statement is allowed.")

    allowed_types = (
        exp.Select,
        exp.Union,
        exp.Intersect,
        exp.Except,
    )

    if not isinstance(statements[0], allowed_types):
        raise PolicyError("Only read-only queries are allowed.")
