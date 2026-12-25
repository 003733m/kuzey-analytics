"""Small domain vocabulary; no database values or benchmark answers."""
import re

from src.period import normalize, ranking_requested as original_ranking


STATUS_ALIASES = {
    "cancelled": r"\biptal\b|\bcancelled\b",
    "pending": r"\bbekleyen\b|\bbeklemede\b|\bpending\b",
    "shipped": r"kargolan(?:an|mış|dı)\b|kargoya veril(?:en|miş|di)\b|\bkargoda\b|\bshipped\b",
    "delivered": (
        r"teslim edil(?:en|miş|di)\b|\bdelivered\b"
        r"|teslimat[ıi]\s+tamamlan\w*"
        r"|(?:alıcıya|müşteriye)\s+ulaş(?:an|mış|tı)\b"
    ),
}
NOT_CANCELLED = (
    r"iptal edilmemiş|iptal edilmeyen|iptal olmayan|iptal hariç"
    r"|iptal dışında kalan"
)
UNSUPPORTED_NEGATION = (
    r"teslim edilme(?:miş|yen|di)|(?:alıcıya|müşteriye)\s+ulaşma(?:mış|yan)"
    r"|kargolanma(?:mış|yan)|kargoya verilme(?:miş|yen)"
)
INACTIVE = (
    r"satışta olmayan|aktif olmayan|\bpasif\b|artık satılmayan"
    r"|artık satma\w*|satıştan kaldırıl\w*|satışa kapalı"
    r"|satışı durdurul\w*"
)
ACTIVE = (
    r"\bsatışta\b|\baktif\b|satışa açık"
    r"|(?:müşterilerin\s+)?satın al(?:ınabil|abil|abilece)\w*"
)

RETURN_METRICS = frozenset({"return_count", "returned_quantity", "refund_amount"})
RETURN_WORD = r"\biade\w*\b|\bgeri\s+öde\w*\b|\brefund\w*\b"
RETURN_RECORD = r"\biade\s+(?:kayd\w*|kayıt\w*|işlem\w*)\b"
RETURN_QUANTITY = (
    r"\b(?:adet|birim)\s+(?:ürün|parça)\b"
    r"|\b(?:ürün|parça)\s+(?:aded\w*|miktar\w*)\b"
    r"|\bkaç\s+(?:ürün|parça)\b"
    r"|\b(?:fiziksel\s+)?birim\s+sayısı\b"
)
RETURN_MONEY = (
    r"\b(?:tutar\w*|meblağ\w*|bedel\w*|para|lira|tl)\b"
)
DERIVED_RETURN = r"\b(?:oran\w*|yüzde\w*|artış\w*|azalış\w*|karşılaştır\w*|ortalama\w*)\b|%"

TURKISH_NUMBERS = {
    "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5,
    "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
}
NUMBER = r"(?:\d{1,4}|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on)"
TOP_N = re.compile(r"\b(?:ilk|top)\s+(" + NUMBER + r")\b")


def status_evidence(question):
    text = normalize(question)
    if re.search(UNSUPPORTED_NEGATION, text):
        return None, True
    if re.search(NOT_CANCELLED, text):
        other = [name for name, pattern in STATUS_ALIASES.items()
                 if name != "cancelled" and re.search(pattern, text)]
        return (None, True) if other else ("not_cancelled", False)
    found = [name for name, pattern in STATUS_ALIASES.items()
             if re.search(pattern, text)]
    return (found[0] if len(found) == 1 else None, len(found) > 1)


def availability_evidence(question):
    text = normalize(question)
    # Remove the negative phrase before checking the positive one.
    negative = bool(re.search(INACTIVE, text))
    positive = bool(re.search(ACTIVE, re.sub(INACTIVE, " ", text)))
    if negative and positive:
        return None, True
    if negative:
        return False, False
    if positive:
        return True, False
    return None, False


def return_metric_hint(question):
    text = normalize(question)
    if not re.search(RETURN_WORD, text) or re.search(DERIVED_RETURN, text):
        return None
    hits = [
        metric for metric, pattern in (
            ("return_count", RETURN_RECORD),
            ("returned_quantity", RETURN_QUANTITY),
            ("refund_amount", RETURN_MONEY),
        )
        if re.search(pattern, text)
    ]
    return hits[0] if len(hits) == 1 else None


def ranking_requested(question):
    return bool(original_ranking(question) or TOP_N.search(normalize(question)))


def ranking_limit(question):
    match = TOP_N.search(normalize(question))
    if not match:
        return None
    value = match.group(1)
    return int(value) if value.isdecimal() else TURKISH_NUMBERS[value]


def ranking_dimension(question):
    text = normalize(question)
    matches = [
        dimension for dimension, pattern in {
            "product": r"\bhangi\s+ürün\w*\b",
            "category": r"\bhangi\s+kategori\w*\b",
            "city": r"\bhangi\s+şehir\w*\b",
            "customer": r"\bhangi\s+müşteri\w*\b",
        }.items()
        if re.search(pattern, text)
    ]
    return matches[0] if len(matches) == 1 else None


def ranking_direction(question):
    text = normalize(question)
    if re.search(r"\ben\s+(?:az|düşük)\b", text):
        return "metric_asc"
    if TOP_N.search(text) or re.search(r"\ben\s+(?:çok|yüksek|fazla)\b", text):
        return "metric_desc"
    return None
