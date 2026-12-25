# Intent and conversation ablation

Same questions, expected intents and controller; only the selected model/prompt/wire schema changes.
Raw first = first response; raw final = final response after existing retries. Calendar fields are evaluated after grounding.
Follow-up raw metric checks relation and changed fields; explicit filter removal is evaluated in merged state.
Grounded = exact intent match (or expected action), not SQL/result accuracy. API/provider errors excluded from semantic denominators and reported separately.
Fresh = extra paraphrases, not an independently hidden test set. Compact is an exploratory bundled representation change, not a factorial arm.

Run: ollama/qwen3:8b; completed=True; suite=ae847b4d97a33b75.

| Provider/model | Split | Variant | Raw first | Raw final | Grounded | API errors / attempted | LLM calls | Median s | Input / output tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| ollama/qwen3:8b | dev | baseline | 1/8 (12.5%) | 1/8 (12.5%) | 4/8 (50.0%) | 0/8 | 9 | 2.12 | 5209 / 715 |
| ollama/qwen3:8b | dev | prompt | 3/8 (37.5%) | 3/8 (37.5%) | 7/8 (87.5%) | 0/8 | 8 | 2.252 | 6034 / 580 |
| ollama/qwen3:8b | fresh | baseline | 1/10 (10.0%) | 1/10 (10.0%) | 5/10 (50.0%) | 0/10 | 11 | 1.677 | 6110 / 787 |
| ollama/qwen3:8b | fresh | prompt | 5/10 (50.0%) | 5/10 (50.0%) | 9/10 (90.0%) | 0/10 | 10 | 0.905 | 7233 / 447 |

## Breakdown by task type

- qwen3:8b / dev / baseline / standalone: grounded 4/6 (66.7%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / dev / baseline / follow_up: grounded 0/2 (0.0%); raw first 0/2 (0.0%); no-model route 0.
- qwen3:8b / dev / prompt / standalone: grounded 5/6 (83.3%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / dev / prompt / follow_up: grounded 2/2 (100.0%); raw first 2/2 (100.0%); no-model route 0.
- qwen3:8b / fresh / baseline / standalone: grounded 5/6 (83.3%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / fresh / baseline / follow_up: grounded 0/4 (0.0%); raw first 0/4 (0.0%); no-model route 0.
- qwen3:8b / fresh / prompt / standalone: grounded 5/6 (83.3%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / fresh / prompt / follow_up: grounded 4/4 (100.0%); raw first 4/4 (100.0%); no-model route 0.

## Failed cases

- qwen3:8b / baseline / D01 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / prompt / D01 (trial 1): {"action": {"expected": "clarify", "actual": "query"}}
- qwen3:8b / baseline / D06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "customers_without_orders", "actual": null}}
- qwen3:8b / baseline / D07 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "İstanbul", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / D08 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F05 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 5, "actual": null}, "category": {"expected": "Kitap", "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Bursa", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F07 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "order_count", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 7, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Ankara", "actual": null}, "status": {"expected": "delivered", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F08 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "category": {"expected": "Kitap", "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Antalya", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": ["month"], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F09 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / prompt / F09 (trial 1): {"action": {"expected": "query", "actual": "unsupported"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "group_by": {"expected": ["city"], "actual": []}}
