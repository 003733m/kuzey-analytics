"""Database-backed city evidence and explicit revenue semantics."""
import re
import unicodedata
from collections import defaultdict

from src.period import normalize


class EntityClarification(ValueError):
    pass


def fold_city(text):
    # One matching representation; the actual stored spelling is returned.
    text = unicodedata.normalize("NFC", text).replace("’", "'")
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return " ".join(text.casefold().split())


def sqlite_nocase(text):
    return text.translate(str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"
    ))


class CityIndex:
    """An index of database values, not a list of hardcoded Turkish cities.

    This patch retains the compiler's existing equality/COLLATE NOCASE
    semantics. It does not aggregate different stored spelling variants.
    """
    def __init__(self, values):
        self.aliases = defaultdict(list)
        for value in values:
            if isinstance(value, str) and value.strip():
                self.aliases[fold_city(value)].append(value)

    def resolve(self, question, model_city=None):
        text = fold_city(question)
        mentions = {}
        scoped = set()
        for key in self.aliases:
            pattern = (
                r"(?<!\w)" + re.escape(key)
                + r"(?:(?P<loc>'?(?:da|de|ta|te)(?:ki|n)?)(?!\w)|(?!\w))"
            )
            for m in re.finditer(pattern, text):
                before = text[max(0, m.start()-40):m.start()]
                after = text[m.end():m.end()+100]
                mentions[key] = m
                # Require location/customer evidence; do not treat a product
                # or person name containing a city as a geographic filter.
                is_scope = bool(
                    (m.group("loc") and re.match(
                        r"\s*(?:yaşayan|oturan|ikamet\w*|bulunan|müşteri\w*|"
                        r"kaç\b|ne\s+kadar|sipariş\w*|satiş\w*|ciro\w*)", after
                    ))
                    or re.match(r"\s+(?:şehr\w*|şehir\w*|müşteri\w*|için\b)", after)
                    or re.search(r"\b(?:şehir|şehri)\s*[:=]?\s*$", before)
                    or re.match(r"\s+(?:hariç|dişinda\w*|olmayan|yaşamayan)", after)
                )
                if is_scope:
                    scoped.add(key)
                    if re.match(
                        r"\s*(?:(?:müşteri\w*|şehir\w*)\s+)?"
                        r"(?:hariç|dişinda\w*|olmayan|yaşamayan|oturmayan)\b",
                        after
                    ):
                        raise EntityClarification(
                            "Şehir dışlama filtresini güvenle temsil edemiyorum."
                        )

        model_key = fold_city(model_city) if isinstance(model_city, str) else None
        if scoped:
            # Multiple named scopes cannot be represented by one city field.
            if len(scoped) != 1 or len(mentions) > 1:
                raise EntityClarification("Hangi tek şehri sorgulamak istiyorsunuz?")
            key = next(iter(scoped))
            if model_key and model_key != key:
                # Explicit user evidence takes precedence over a model mistake.
                model_key = None
        elif model_key:
            if model_key not in self.aliases or model_key not in mentions:
                raise EntityClarification("Belirtilen şehir filtresini doğrulayamadım.")
            if len(mentions) != 1:
                raise EntityClarification("Hangi tek şehri sorgulamak istiyorsunuz?")
            key = model_key
        else:
            return None

        # Prefer the spelling actually used by the question: SQLite NOCASE
        # is ASCII only. Do not silently change the SQL predicate semantics.
        values = self.aliases[key]
        spellings = [
            v for v in values
            if re.search(r"(?<!\w)" + re.escape(v.strip()) + r"(?!\w)",
                         question.replace("’", "'"), flags=re.ASCII | re.IGNORECASE)
        ]
        pool = spellings or values
        return sorted(pool, key=lambda v: (v != v.strip(), not v[0].isupper(), v))[0]


# Match only explicit refund treatment. No arbitrary "iade" -> net rule.
REFUND = (
    r"\b(?:iade\w*|geri\s+öde\w*)"
    r"(?:\s+(?:edilen|tutar\w*|miktar\w*|bedel\w*|"
    r"ödenen|toplam\w*|para\w*)){0,4}\s+"
)
NET = REFUND + (
    r"(?:sonra|sonrası|sonrasında|düşerek|düşülerek|düşüldükten\s+sonra|"
    r"düşüldü(?:ğünde|kten\s+sonra)|çıkararak|çıkarıldıktan\s+sonra|"
    r"çıkarılmış|düşülmüş)\b"
)
GROSS = REFUND + (
    r"(?:hariç|düşmeden|düşülmeden|çıkarmadan|çıkarılmadan|"
    r"hesaba\s+katma|hesaba\s+katmadan|hesaba\s+katmayarak|dahil\s+etmeden)\b"
)
NET_LABEL = r"\bnet\s+(?:(?:toplam|satış)\s+)*(?:ciro\w*|hasılat\w*|gelir\w*)"
GROSS_LABEL = r"\bbrüt\s+(?:(?:toplam|satış)\s+)*(?:ciro\w*|hasılat\w*|gelir\w*)"


def refund_revenue_evidence(question):
    text = normalize(question)
    gross = bool(re.search(GROSS, text) or re.search(GROSS_LABEL, text))
    net = bool(re.search(NET, text) or re.search(NET_LABEL, text))
    if (net and gross) or re.search(
        r"(?:" + NET + "|" + GROSS + "|" + NET_LABEL + "|" + GROSS_LABEL
        + r")\s+(?:değil|olmasın|istemiyorum)\b", text
    ):
        return None, True
    if net:
        return "net_revenue", False
    if gross:
        return "gross_revenue", False
    return None, False
