from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Literal

from pydantic import BaseModel, Field


class ClarificationRequired(Exception):
    pass


class OrderCountIntent(BaseModel):
    metric: Literal["order_count"] = "order_count"

    status: Literal[
        "all",
        "pending",
        "shipped",
        "delivered",
        "cancelled",
    ] = "all"

    year: int | None = Field(
        default=None, ge=1900, le=9998
    )

    month: int | None = Field(
        default=None, ge=1, le=12
    )


@dataclass(frozen=True)
class CompiledQuery:
    sql: str
    assumption: str | None


TURKEY_TIME = timezone(timedelta(hours=3))


def compile_order_count(
    intent: OrderCountIntent,
    reporting_years: list[str],
) -> CompiledQuery:
    year = intent.year
    month = intent.month
    assumption = None

    if month is not None and year is None:
        if len(reporting_years) != 1:
            raise ClarificationRequired(
                "Hangi yılı kastediyorsunuz?"
            )

        year = int(reporting_years[0])
        assumption = (
            f"Raporlama yılı {year} olarak kabul edildi."
        )

    predicates = []

    if intent.status != "all":
        predicates.append(
            f"status = '{intent.status}'"
        )

    if year is not None:
        start = datetime(
            year,
            month or 1,
            1,
            tzinfo=TURKEY_TIME,
        )

        if month is None or month == 12:
            end = datetime(
                year + 1,
                1,
                1,
                tzinfo=TURKEY_TIME,
            )
        else:
            end = datetime(
                year,
                month + 1,
                1,
                tzinfo=TURKEY_TIME,
            )

        utc_start = start.astimezone(
            timezone.utc
        ).strftime("%Y-%m-%d %H:%M:%S")

        utc_end = end.astimezone(
            timezone.utc
        ).strftime("%Y-%m-%d %H:%M:%S")

        predicates.extend([
            f"order_ts >= '{utc_start}'",
            f"order_ts < '{utc_end}'",
        ])

    sql = "SELECT COUNT(*) AS order_count FROM orders"

    if predicates:
        sql += " WHERE " + " AND ".join(predicates)

    return CompiledQuery(
        sql=sql,
        assumption=assumption,
    )
