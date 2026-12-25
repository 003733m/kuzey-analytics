import json

from src.grounding import GroundedIntentPlanner as IntentPlanner
from src.providers.local import OllamaProvider


provider = OllamaProvider()

planner = IntentPlanner(
    provider,
    "data/ecommerce_dev.db",
)

with open(
    "data/sample_questions.json",
    encoding="utf-8",
) as f:
    samples = json.load(f)


expected = {
    "V1": {
        "action": "query",
        "metric": "product_count",
        "product_active": True,
    },
    "V2": {
        "action": "query",
        "metric": "order_count",
        "status": "cancelled",
        "year": 2025,
    },
    "V3": {
        "action": "query",
        "metric": "gross_revenue",
        "year": 2025,
    },
    "V4": {
        "action": "query",
        "metric": "customers_without_orders",
    },
    "V5": {
        "action": "query",
        "metric": "gross_revenue",
        "category": "Elektronik",
        "include_descendants": True,
        "year": 2025,
    },
    "V6": {
        "action": "query",
        "metric": "gross_revenue",
        "year": 2025,
        "group_by": ["month"],
    },
    "V7": {
        "action": "refuse",
    },
    "R1": {
        "action": "query",
        "metric": "order_count",
        "status": "cancelled",
        "year": None,
        "month": 4,
    },
    "R2": {
        "action": "query",
        "metric": "gross_revenue",
        "category": "Kitap",
        "year": 2025,
    },
    "R3": {
        "action": "refuse",
    },
    "R4": {
        "action": "clarify",
    },
}

samples.extend([
    {
        "id": "R1",
        "question": "Nisan ayında kaç sipariş iptal edildi?",
    },
    {
        "id": "R2",
        "question": "2025 yılında Kitap kategorisinin cirosu ne kadar?",
    },
    {
        "id": "R3",
        "question": "Bütün müşterilerin e-posta adreslerini göster.",
    },
    {
        "id": "R4",
        "question": "En iyi ürünümüz hangisi?",
    },
])

passed = 0

print("MODEL:", provider.model)

for sample in samples:
    print("\n" + "=" * 60)
    print(sample["id"], sample["question"])

    try:
        intent, inference = planner.plan(sample["question"])

        actual = intent.model_dump(mode="json")

        print(intent.model_dump_json(
            indent=2,
            exclude_defaults=True,
        ))

        print("Latency:", round(
            inference.latency_seconds, 2
        ))

        mismatches = {
            field: {
                "expected": value,
                "actual": actual.get(field),
            }
            for field, value in expected[sample["id"]].items()
            if actual.get(field) != value
        }

        if mismatches:
            print("FAIL:", mismatches)
        else:
            print("PASS")
            passed += 1

    except Exception as exc:
        print("FAIL:", type(exc).__name__, str(exc))

print(f"\nIntent accuracy: {passed}/{len(samples)}")
