import re

from src.intent import QueryIntent
from src.period import (
    normalize,
    extract_period,
    PeriodClarification,
)


REVENUE_METRICS = {
    "gross_revenue",
    "net_revenue",
}

REVENUE_PATTERN = re.compile(
    r"\b(?:ciro\w*|hasılat\w*|gross_revenue|net_revenue)\b"
    r"|\bsatış\s+gelir\w*\b"
)

DERIVED_PATTERN = re.compile(
    r"\b(?:yüzde\w*|oran\w*|artış\w*|azalış\w*"
    r"|büyüme\w*|karşılaştır\w*|ortalama\w*"
    r"|değişim\w*|farkı|farkını|payı|payını)\b|%"
)

GROUP_PATTERNS = {
    "month": r"\b(?:aylara göre|ay bazında|aylık|ay ay|her ay)\b",
    "day": r"\b(?:günlere göre|gün bazında|günlük|her gün)\b",
    "year": r"\b(?:yıllara göre|yıl bazında|yıllık|her yıl)\b",
}

YEAR_PATTERN = (
    r"\b(?:19|20)\d{2}"
    r"(?:['’](?:de|da|te|ta|nin|nın|in|ın))?\b"
)

DATE_PATTERN = r"\b\d{4}-\d{2}-\d{2}\b"

MONTH_PATTERN = (
    r"\b(?:ocak|şubat|mart|nisan|mayıs|haziran"
    r"|temmuz|ağustos|eylül|ekim|kasım|aralık)"
    r"(?:['’]?(?:da|de|ta|te|ın|in|un|ün))?\b"
)


def revenue_requested(question):
    return bool(REVENUE_PATTERN.search(normalize(question)))


def complex_revenue_request(question):
    text = normalize(question)

    if not revenue_requested(question):
        return False

    return bool(
        DERIVED_PATTERN.search(text)
        or (
            re.search(r"\bnet\b", text)
            and re.search(r"\bbrüt\b", text)
        )
        or (
            len(REVENUE_PATTERN.findall(text)) > 1
            and re.search(r"\bve\b", text)
        )
    )


def revenue_metric_hint(question):
    text = normalize(question)

    if not revenue_requested(question):
        return None

    if complex_revenue_request(question):
        return None

    # Refund-related wording may require non-trivial
    # interpretation, so do not force a simple metric.
    if re.search(r"\biade\w*|geri\s+öden\w*", text):
        return None

    if re.search(
        r"\bnet\s+(?:(?:toplam|satış)\s+)*"
        r"(?:ciro\w*|hasılat\w*|gelir\w*)\b"
        r"|\bnet_revenue\b",
        text,
    ):
        return "net_revenue"

    # Avoid silently interpreting unusual net wording.
    if re.search(r"\bnet\b", text):
        return None

    return "gross_revenue"


def simple_revenue_intent(question, categories):
    metric = revenue_metric_hint(question)

    if metric is None:
        return None

    text = normalize(question)

    try:
        period = extract_period(question)
    except PeriodClarification:
        return None

    matches = [
        name for name in categories
        if re.search(
            r"(?<!\w)" + re.escape(normalize(name)) + r"(?!\w)",
            text,
        )
    ]

    if len(matches) > 1:
        return None

    category = matches[0] if matches else None

    # Require explicit category context for this fast path.
    if category and not re.search(r"\bkategori\w*\b", text):
        return None

    descendants = bool(
        re.search(r"\balt\s+kategori\w*\b", text)
    )

    if descendants:
        if not category:
            return None

        if re.search(r"\b(?:hariç|sadece|yalnızca)\b", text):
            return None

        if not re.search(r"\b(?:dahil|birlikte)\b", text):
            return None

    groups = [
        name for name, pattern in GROUP_PATTERNS.items()
        if re.search(pattern, text)
    ]

    if len(groups) > 1:
        return None

    # Verify that no unrecognized scope remains.
    remainder = text

    if category:
        remainder = re.sub(
            r"(?<!\w)" + re.escape(normalize(category)) + r"(?!\w)",
            " ",
            remainder,
        )

        remainder = re.sub(
            r"\bkategori\w*\b|\bürünler\w*\b",
            " ",
            remainder,
        )

    if descendants:
        remainder = re.sub(
            r"\b(?:alt|dahil|birlikte|kendisi|ve"
            r"|bütün|tüm|düşünüldüğünde)\b",
            " ",
            remainder,
        )

    for pattern in GROUP_PATTERNS.values():
        remainder = re.sub(pattern, " ", remainder)

    if re.search(DATE_PATTERN, remainder):
        if not period.get("date_from") or not period.get("date_to"):
            return None

        remainder = re.sub(DATE_PATTERN, " ", remainder)

        remainder = re.sub(
            r"\b(?:iki tarih de dahil olmak üzere"
            r"|arasında|ile)\b",
            " ",
            remainder,
        )

    if re.search(YEAR_PATTERN, remainder):
        if period.get("year") is None and not period.get("date_from"):
            return None

        remainder = re.sub(YEAR_PATTERN, " ", remainder)

    if re.search(MONTH_PATTERN, remainder):
        if period.get("month") is None and not period.get("date_from"):
            return None

        remainder = re.sub(MONTH_PATTERN, " ", remainder)

    if any(value is not None for value in period.values()):
        remainder = re.sub(
            r"\b(?:yıl|yılı|yılında|yılının|yılına"
            r"|ay|ayı|ayında|ayının|tarihleri|tarihinde"
            r"|dönemi|döneminde)\b",
            " ",
            remainder,
        )

    remainder = REVENUE_PATTERN.sub(" ", remainder)

    allowed_words = set("""
        net brüt toplam satış
        ne kadar kaç lira liralık tl
        tutarı tutarını nedir
        hesapla hesaplayabilir misin
        göster verir bize sağladı
        yaptık ettik oldu için
    """.split())

    if groups:
        allowed_words.update({
            "nasıl", "dağıldı", "dağılımı",
        })

    remaining_words = set(
        re.findall(r"\w+", remainder)
    )

    # Unknown details must not be silently discarded.
    if remaining_words - allowed_words:
        return None

    return QueryIntent(
        action="query",
        metric=metric,
        category=category,
        include_descendants=descendants,
        group_by=groups,
        **period,
    )


def verified_revenue_metric(question):
    """Explicit refund evidence for semantic validation, not fast-path routing."""
    from src.semantic_evidence import refund_revenue_evidence

    if not revenue_requested(question) or complex_revenue_request(question):
        return None, False
    metric, ambiguous = refund_revenue_evidence(question)
    if ambiguous:
        return None, True
    return metric or revenue_metric_hint(question), False
