"""Conservative zero-model path for explicitly supported scalar counts.

Any unrecognized word or scope sends the question to semantic planning.
"""
import re

from src.intent import QueryIntent
from src.period import extract_period, PeriodClarification, normalize
from src.revenue_guard import revenue_requested

YEAR_PATTERN = r"\b(?:19|20|21)\d{2}\b"
MONTH_PATTERN = r"\b(?:ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık)\b"
DATE_PATTERN = r"\b\d{4}-\d{2}-\d{2}\b"
from src.metric_evidence import (
    STATUS_ALIASES, NOT_CANCELLED, INACTIVE, ACTIVE,
    status_evidence, availability_evidence, return_metric_hint,
    RETURN_RECORD, RETURN_QUANTITY, RETURN_MONEY, RETURN_WORD,
    ranking_requested,
)

COUNT_CUE = r"\b(?:kaç|sayısı|sayısını|adedini|adedi|tanesi)\b"
FILLER = set("""
    kaç tane tanesi var mevcut bulunuyor bulunmakta
    olan olduğunu toplam farklı sayısı sayısını nedir ne kadar
    adet birim fiziksel sayısını hesapla hesaplayabilir misin göster
    yıl yılı yılında yılının yılına ay ayı ayında ayının tarihli
    döneminde boyunca içinde için ait olarak da de
    bir ayrı ürün ürünler ürünlerin sipariş siparişler
    siparişlerin siparişlerden siparişlerimizden siparişimiz
    siparişlerimizin siparişlerimiz şu anda şimdiki durumda
    kataloğumuzda halen hâlen
""".split())


def simple_operational_intent(question):
    text = normalize(question)
    if revenue_requested(question) or ranking_requested(question):
        return None
    if not re.search(COUNT_CUE, text):
        return None
    try:
        period = extract_period(question)
    except PeriodClarification:
        return None

    remainder = text
    status, status_ambiguous = status_evidence(question)
    available, availability_ambiguous = availability_evidence(question)
    refund = return_metric_hint(question)
    fields = {}

    if refund in {"return_count", "returned_quantity"}:
        metric = refund
        remainder = re.sub(
            r"\biade\s+yoluyla\b|\bmağazaya\s+geri\s+dönen\b"
            r"|\bkaydı\s+açılmış\b|\biade\s+edil(?:en|di|miş)\b",
            " ", remainder,
        )
        remainder = re.sub(RETURN_RECORD, " ", remainder)
        remainder = re.sub(RETURN_QUANTITY, " ", remainder)
        remainder = re.sub(RETURN_WORD, " ", remainder)
        fields["refund_basis"] = "return_date"
    elif (
        not status_ambiguous and status is not None
        and re.search(r"\bsipariş\w*\b", text)
    ):
        metric = "order_count"
        fields["status"] = status
        remainder = re.sub(NOT_CANCELLED, " ", remainder)
        remainder = re.sub(
            r"\biptal\s+edil(?:en|di|miş)\b|\biptal\s+durumunda\b",
            " ", remainder,
        )
        for pattern in STATUS_ALIASES.values():
            remainder = re.sub(pattern, " ", remainder)
    elif (
        not availability_ambiguous and available is not None
        and re.search(r"\bürün\w*\b", text)
    ):
        metric = "product_count"
        fields["product_active"] = available
        remainder = re.sub(INACTIVE, " ", remainder)
        remainder = re.sub(ACTIVE, " ", remainder)
    else:
        return None

    # No date scopes are supported for current product availability.
    if metric == "product_count" and any(v is not None for v in period.values()):
        return None

    if re.search(DATE_PATTERN, remainder):
        if not period.get("date_from") or not period.get("date_to"):
            return None
        remainder = re.sub(DATE_PATTERN, " ", remainder)
        remainder = re.sub(r"\b(?:ile|arasında|iki tarih de dahil olmak üzere)\b", " ", remainder)
    if re.search(YEAR_PATTERN, remainder):
        if period.get("year") is None and not period.get("date_from"):
            return None
        remainder = re.sub(YEAR_PATTERN, " ", remainder)
    if re.search(MONTH_PATTERN, remainder):
        if period.get("month") is None and not period.get("date_from"):
            return None
        remainder = re.sub(MONTH_PATTERN, " ", remainder)

    if set(re.findall(r"\w+", remainder)) - FILLER:
        return None
    return QueryIntent(action="query", metric=metric, **period, **fields)
