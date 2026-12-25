import re

from datetime import date


class PeriodClarification(Exception):
    pass


MONTHS = {
    "ocak": 1,
    "şubat": 2,
    "mart": 3,
    "nisan": 4,
    "mayıs": 5,
    "haziran": 6,
    "temmuz": 7,
    "ağustos": 8,
    "eylül": 9,
    "ekim": 10,
    "kasım": 11,
    "aralık": 12,
}


def normalize(text: str) -> str:
    return text.casefold().replace("\u0307", "")


def ranking_requested(question: str) -> bool:
    text = normalize(question)

    return bool(re.search(
        r"\ben\s+(çok|az|yüksek|düşük|fazla|iyi|kötü)"
        r"|\bilk\s+\d+"
        r"|\btop\s+\d+"
        r"|sırala|artan|azalan|büyükten|küçükten",
        text,
    ))


def extract_period(question: str) -> dict:
    text = normalize(question)

    result = {
        "year": None,
        "month": None,
        "date_from": None,
        "date_to": None,
    }

    # Explicit ISO dates or Turkish numeric dates.
    dates = []

    pattern = (
        r"(?<!\d)"
        r"(?:"
        r"(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"
        r"|"
        r"(?P<td>\d{1,2})\.(?P<tm>\d{1,2})\.(?P<ty>\d{4})"
        r")"
        r"(?!\d)"
    )

    for match in re.finditer(pattern, text):
        try:
            if match.group("iy"):
                value = date(
                    int(match.group("iy")),
                    int(match.group("im")),
                    int(match.group("id")),
                )
            else:
                value = date(
                    int(match.group("ty")),
                    int(match.group("tm")),
                    int(match.group("td")),
                )

            dates.append(value)

        except ValueError:
            raise PeriodClarification(
                "Geçerli bir tarih belirtir misiniz?"
            )

    if len(dates) > 2:
        raise PeriodClarification(
            "Hangi tarih aralığını kullanmalıyım?"
        )

    if dates:
        if len(dates) == 1 and re.search(
            r"sonra|önce|itibaren|kadar", text
        ):
            raise PeriodClarification(
                "Başlangıç ve bitiş tarihlerini belirtir misiniz?"
            )

        if dates[0] > dates[-1]:
            raise PeriodClarification(
                "Başlangıç tarihi bitişten sonra olamaz."
            )

        result["date_from"] = dates[0]
        result["date_to"] = dates[-1]

        return result

    if re.search(
        r"\b(bugün|dün|bu ay|geçen ay|bu yıl|geçen yıl)"
        r"|\bson\s+\d+\s*(gün|hafta|ay|yıl)"
        r"|çeyrek",
        text,
    ):
        raise PeriodClarification(
            "Raporlama dönemini açık bir yıl, ay veya "
            "tarih aralığıyla belirtir misiniz?"
        )

    years = set(
        int(value)
        for value in re.findall(
            r"(?<!\d)((?:19|20)\d{2})(?!\d)",
            text,
        )
    )

    if len(years) > 1:
        raise PeriodClarification(
            "Hangi raporlama yılını kullanmalıyım?"
        )

    months = set()

    for name, number in MONTHS.items():
        pattern = (
            r"(?<!\w)"
            + name
            + r"(?:['’]?(?:da|de|ta|te|dan|den|tan|ten|ın|in|un|ün))?"
            + r"(?!\w)"
        )

        if re.search(pattern, text):
            months.add(number)

    if len(months) > 1:
        raise PeriodClarification(
            "Hangi ay veya tarih aralığını kastediyorsunuz?"
        )

    if years:
        result["year"] = next(iter(years))

    if months:
        result["month"] = next(iter(months))

    return result
