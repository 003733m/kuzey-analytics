import re

from src.intent import IntentPlanner, QueryIntent
from src.semantic_evidence import CityIndex, EntityClarification
from src.executor import SecureExecutor
from src.period import normalize
from src.metric_evidence import status_evidence, availability_evidence, ranking_requested


STATUS_PATTERNS = {
    "cancelled": r"\biptal\b|\bcancelled\b",
    "pending": r"\bbekleyen\b|\bbeklemede\b|\bpending\b",
    "shipped": r"kargolan|kargoya veril|kargoda|\bshipped\b",
    "delivered": r"teslim edil|\bdelivered\b",
}

GROUP_PATTERNS = {
    "month": r"aylara göre|aylık|ay ay|her ay|ay bazında",
    "year": r"yıllara göre|yıllık|her yıl|yıl bazında",
    "day": r"günlere göre|günlük|her gün|gün bazında",
    "category": r"kategorilere göre|kategori bazında|her kategori",
    "product": r"ürünlere göre|ürün bazında|her ürün",
    "city": r"şehirlere göre|şehir bazında|her şehir",
    "customer": r"müşterilere göre|müşteri bazında|her müşteri",
    "status": r"durumlarına göre|durum bazında",
    "coupon": r"kuponlara göre|kupon bazında",
    "return_reason": r"iade nedenlerine göre|iade sebebine göre",
}


class GroundedIntentPlanner:
    def __init__(self, provider, db_path):
        self.planner = IntentPlanner(provider, db_path)
        self.reporting_years = self.planner.reporting_years

        result = SecureExecutor(db_path).execute(
            "SELECT name FROM categories ORDER BY name"
        )

        self.categories = [
            row[0] for row in result.rows if row[0]
        ]
        city_result = SecureExecutor(db_path).execute(
            "SELECT DISTINCT city FROM customers WHERE city IS NOT NULL ORDER BY city"
        )
        self.city_index = CityIndex(row[0] for row in city_result.rows)


    def plan(self, question):
        text = normalize(question)

        matches = [
            name
            for name in self.categories
            if re.search(
                r"(?<!\w)" + re.escape(normalize(name)) + r"(?!\w)",
                text,
            )
        ]

        intent, inference = self.planner.plan(
            question,
            category_mentions=matches,
        )

        ambiguous_quality_ranking = re.search(
            r"\ben\s+(?:iyi|başarılı|verimli|güçlü)\b"
            r"|\ben\s+iyi\s+performans\b",
            text,
        )

        explicit_metric = re.search(
            r"\b(?:ciro\w*|hasılat\w*|gelir\w*"
            r"|fiyat\w*|kâr\w*|kar\w*"
            r"|adet\w*|miktar\w*"
            r"|satılan|satış\s+sayısı"
            r"|sipariş\s+sayısı"
            r"|müşteri\s+sayısı"
            r"|iade\s+(?:sayısı|oranı|tutarı)"
            r"|indirim\s+tutarı)\b",
            text,
        )

        if (
            intent.action in {"query", "unsupported"}
            and ambiguous_quality_ranking
            and not explicit_metric
        ):
            return QueryIntent(
                action="clarify",
                message=(
                    "Başarıyı hangi metriğe göre "
                    "değerlendirmemi istersiniz? "
                    "Örneğin ciro, satış adedi, "
                    "sipariş sayısı veya iade oranı."
                ),
            ), inference

        if intent.action != "query":
            return intent, inference

        data = intent.model_dump()

        # Only explicit evidence may recover or replace a named city filter.
        try:
            data["city"] = self.city_index.resolve(question, data.get("city"))
        except EntityClarification as exc:
            return QueryIntent(action="clarify", message=str(exc)), inference

        if data["metric"] in {"gross_revenue", "net_revenue"}:
            from src.revenue_guard import verified_revenue_metric
            metric, ambiguous = verified_revenue_metric(question)
            if ambiguous:
                return QueryIntent(
                    action="clarify", message="Brüt mü net ciro mu istiyorsunuz?"
                ), inference
            if metric is not None:
                data["metric"] = metric


        # Distinguish return records from returned product units.
        if data["metric"] in {
            "return_count", "returned_quantity"
        }:
            record_requested = re.search(
                r"\biade\s+(?:kayd\w*|kayıt\w*|işlem\w*)\b",
                text,
            )

            quantity_requested = re.search(
                r"\b(?:adet|birim)\s+(?:ürün|parça)\b"
                r"|\b(?:ürün|parça)\s+(?:aded\w*|miktar\w*)\b"
                r"|\bkaç\s+(?:ürün|parça)\b",
                text,
            )

            if record_requested and not quantity_requested:
                data["metric"] = "return_count"

            elif quantity_requested and not record_requested:
                data["metric"] = "returned_quantity"

        # Correct explicit shipping-fee requests misclassified
        # as gross revenue. Do not override mixed metrics.
        if (
            data["metric"] == "gross_revenue"
            and re.search(
                r"\b(?:kargo|gönderim|teslimat)\s+"
                r"(?:ücret|bedel|tutar)\w*",
                text,
            )
            and not re.search(
                r"\b(?:ciro\w*|hasılat\w*|gelir\w*|satış\w*"
                r"|ortalama|başına|hariç|dahil|oran\w*"
                r"|yüzde|karşılaştır\w*)\b",
                text,
            )
        ):
            data["metric"] = "shipping_fee_total"

        # Correct explicit domain evidence without erasing indirect LLM filters.
        status, ambiguous = status_evidence(question)
        if ambiguous:
            return QueryIntent(action="clarify", message="Hangi sipariş durumunu kullanmalıyım?"), inference
        if status is not None:
            data["status"] = status

        active, ambiguous = availability_evidence(question)
        if ambiguous:
            return QueryIntent(action="clarify", message="Hangi satış durumunu kastediyorsunuz?"), inference
        if active is not None:
            data["product_active"] = active

        # Entity grounding against actual category names.
        if len(matches) > 1:
            return QueryIntent(
                action="clarify",
                message="Hangi kategoriyi sorgulamak istiyorsunuz?",
            ), inference

        if matches:
            data["category"] = matches[0]
        elif intent.category:
            return QueryIntent(
                action="clarify",
                message="Belirtilen kategoriyi doğrulayamadım.",
            ), inference

        data["include_descendants"] = bool(
            data["category"]
            and re.search(r"alt kategor", text)
            and not re.search(r"alt kategor\w*\s+hariç", text)
        )

        # A filter is not a grouping dimension.
        groups = [
            dimension
            for dimension, pattern in GROUP_PATTERNS.items()
            if re.search(pattern, text)
        ]

        if groups:
            data["group_by"] = groups[:2]

        elif (
            not ranking_requested(question)
            and not re.search(
                r"göre|bazında|kırılım|dağılım|ayrı ayrı",
                text,
            )
        ):
            data["group_by"] = []

        # Refund timing is relevant only for refund-related metrics.
        if data["metric"] not in {
            "net_revenue",
            "refund_amount",
            "return_count",
            "returned_quantity",
        }:
            data["refund_basis"] = "return_date"

        elif not re.search(
            r"sipariş\w*\s+ait|sipariş\w*\s+ilişkin",
            text,
        ):
            data["refund_basis"] = "return_date"

        return QueryIntent.model_validate(data), inference
