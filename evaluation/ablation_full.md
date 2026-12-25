# Intent and conversation ablation

Same questions, expected intents and controller; only the selected model/prompt/wire schema changes.
Raw first = first response; raw final = final response after existing retries. Calendar fields are evaluated after grounding.
Follow-up raw metric checks relation and changed fields; explicit filter removal is evaluated in merged state.
Grounded = exact intent match (or expected action), not SQL/result accuracy. API/provider errors excluded from semantic denominators and reported separately.
Fresh = extra paraphrases, not an independently hidden test set. Compact is an exploratory bundled representation change, not a factorial arm.

Run: ollama/qwen3:8b; completed=True; suite=ac35add3aef6331f.
Run: gemini/gemini-helium; completed=False; suite=ac35add3aef6331f.
Run: ollama/qwen3:8b; completed=True; suite=909b902b05a5e819.
Run: gemini/gemini-helium; completed=False; suite=909b902b05a5e819.

| Provider/model | Split | Variant | Raw first | Raw final | Grounded | API errors / attempted | LLM calls | Median s | Input / output tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| ollama/qwen3:8b | dev | baseline | 1/8 (12.5%) | 1/8 (12.5%) | 3/8 (37.5%) | 0/8 | 9 | 1.907 | 5209 / 717 |
| ollama/qwen3:8b | dev | prompt | 3/8 (37.5%) | 3/8 (37.5%) | 6/8 (75.0%) | 0/8 | 8 | 1.912 | 6034 / 564 |
| ollama/qwen3:8b | dev | schema | 0/8 (0.0%) | 0/8 (0.0%) | 0/8 (0.0%) | 0/8 | 10 | 3.962 | 5826 / 1656 |
| ollama/qwen3:8b | dev | both | 0/8 (0.0%) | 0/8 (0.0%) | 1/8 (12.5%) | 0/8 | 8 | 3.445 | 6034 / 1114 |
| ollama/qwen3:8b | dev | compact | 1/8 (12.5%) | 1/8 (12.5%) | 1/8 (12.5%) | 0/8 | 11 | 1.241 | 9459 / 743 |
| gemini/gemini-helium | dev | baseline | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 1/3 | 2 | 1.579 | 3557 / 62 |
| gemini/gemini-helium | dev | prompt | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 2/3 | 1 | 2.403 | 1977 / 87 |
| gemini/gemini-helium | dev | schema | 1/3 (33.3%) | 1/3 (33.3%) | 1/3 (33.3%) | 0/3 | 4 | 14.213 | 7379 / 520 |
| gemini/gemini-helium | dev | both | 2/3 (66.7%) | 2/3 (66.7%) | 2/3 (66.7%) | 1/4 | 3 | 7.725 | 6141 / 512 |
| gemini/gemini-helium | dev | compact | 3/3 (100.0%) | 3/3 (100.0%) | 3/3 (100.0%) | 1/4 | 3 | 5.471 | 5301 / 125 |
| ollama/qwen3:8b | fresh | baseline | 1/10 (10.0%) | 1/10 (10.0%) | 4/10 (40.0%) | 0/10 | 11 | 1.95 | 6110 / 800 |
| ollama/qwen3:8b | fresh | prompt | 5/10 (50.0%) | 5/10 (50.0%) | 8/10 (80.0%) | 0/10 | 10 | 0.887 | 7233 / 447 |
| gemini/gemini-helium | fresh | baseline | n/a | n/a | n/a | 1/1 | 0 | n/a | 0 / 0 |
| gemini/gemini-helium | fresh | prompt | n/a | n/a | n/a | 2/2 | 0 | n/a | 0 / 0 |

## Breakdown by task type

- qwen3:8b / dev / baseline / standalone: grounded 3/6 (50.0%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / dev / baseline / follow_up: grounded 0/2 (0.0%); raw first 0/2 (0.0%); no-model route 0.
- qwen3:8b / dev / prompt / standalone: grounded 4/6 (66.7%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / dev / prompt / follow_up: grounded 2/2 (100.0%); raw first 2/2 (100.0%); no-model route 0.
- qwen3:8b / dev / schema / standalone: grounded 0/6 (0.0%); raw first 0/6 (0.0%); no-model route 0.
- qwen3:8b / dev / schema / follow_up: grounded 0/2 (0.0%); raw first 0/2 (0.0%); no-model route 0.
- qwen3:8b / dev / both / standalone: grounded 1/6 (16.7%); raw first 0/6 (0.0%); no-model route 0.
- qwen3:8b / dev / both / follow_up: grounded 0/2 (0.0%); raw first 0/2 (0.0%); no-model route 0.
- qwen3:8b / dev / compact / standalone: grounded 0/6 (0.0%); raw first 0/6 (0.0%); no-model route 0.
- qwen3:8b / dev / compact / follow_up: grounded 1/2 (50.0%); raw first 1/2 (50.0%); no-model route 0.
- gemini-helium / dev / baseline / standalone: grounded 2/2 (100.0%); raw first 2/2 (100.0%); no-model route 0.
- gemini-helium / dev / prompt / standalone: grounded 1/1 (100.0%); raw first 1/1 (100.0%); no-model route 0.
- gemini-helium / dev / schema / standalone: grounded 1/3 (33.3%); raw first 1/3 (33.3%); no-model route 0.
- gemini-helium / dev / both / standalone: grounded 2/3 (66.7%); raw first 2/3 (66.7%); no-model route 0.
- gemini-helium / dev / compact / standalone: grounded 3/3 (100.0%); raw first 3/3 (100.0%); no-model route 0.
- qwen3:8b / fresh / baseline / standalone: grounded 4/6 (66.7%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / fresh / baseline / follow_up: grounded 0/4 (0.0%); raw first 0/4 (0.0%); no-model route 0.
- qwen3:8b / fresh / prompt / standalone: grounded 4/6 (66.7%); raw first 1/6 (16.7%); no-model route 0.
- qwen3:8b / fresh / prompt / follow_up: grounded 4/4 (100.0%); raw first 4/4 (100.0%); no-model route 0.
- gemini-helium / fresh / baseline / standalone: grounded n/a; raw first n/a; no-model route 0.
- gemini-helium / fresh / prompt / standalone: grounded n/a; raw first n/a; no-model route 0.

## Failed cases

- qwen3:8b / baseline / D01 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / prompt / D01 (trial 1): {"action": {"expected": "clarify", "actual": "query"}}
- qwen3:8b / schema / D01 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / compact / D01 (trial 1): {"action": {"expected": "clarify", "actual": "query"}}
- qwen3:8b / schema / D02 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 3, "actual": null}}
- qwen3:8b / both / D02 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 3, "actual": null}}
- qwen3:8b / compact / D02 (trial 1): {"status": {"expected": null, "actual": "delivered"}, "product_active": {"expected": null, "actual": true}}
- qwen3:8b / schema / D03 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "order_count", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 7, "actual": null}, "status": {"expected": "delivered", "actual": null}}
- qwen3:8b / both / D03 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "order_count", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 7, "actual": null}, "status": {"expected": "delivered", "actual": null}}
- qwen3:8b / compact / D03 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / both / D04 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 5, "actual": null}, "city": {"expected": "Ankara", "actual": null}}
- qwen3:8b / compact / D04 (trial 1): {"status": {"expected": null, "actual": "delivered"}, "product_active": {"expected": null, "actual": true}}
- qwen3:8b / baseline / D04 (trial 1): {"city": {"expected": "Ankara", "actual": null}}
- qwen3:8b / prompt / D04 (trial 1): {"metric": {"expected": "net_revenue", "actual": "gross_revenue"}, "city": {"expected": "Ankara", "actual": null}}
- qwen3:8b / schema / D04 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 5, "actual": null}, "city": {"expected": "Ankara", "actual": null}}
- qwen3:8b / compact / D05 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / schema / D05 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "units_sold", "actual": null}, "year": {"expected": 2025, "actual": null}, "group_by": {"expected": ["product"], "actual": []}, "sort": {"expected": "metric_desc", "actual": "none"}, "limit": {"expected": 3, "actual": null}}
- qwen3:8b / both / D05 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "units_sold", "actual": null}, "year": {"expected": 2025, "actual": null}, "group_by": {"expected": ["product"], "actual": []}, "sort": {"expected": "metric_desc", "actual": "none"}, "limit": {"expected": 3, "actual": null}}
- qwen3:8b / baseline / D06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "customers_without_orders", "actual": null}}
- qwen3:8b / schema / D06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "customers_without_orders", "actual": null}}
- qwen3:8b / both / D06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "customers_without_orders", "actual": null}}
- qwen3:8b / compact / D06 (trial 1): {"customer": {"expected": null, "actual": "not_deleted"}, "product_active": {"expected": null, "actual": true}}
- qwen3:8b / schema / D07 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "İstanbul", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / both / D07 (trial 1): {"error": "ValueError: Ungrounded entity"}
- qwen3:8b / baseline / D07 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "İstanbul", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / schema / D08 (trial 1): {"action": {"expected": "query", "actual": "new"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / both / D08 (trial 1): {"error": "ValueError: Ungrounded entity"}
- qwen3:8b / compact / D08 (trial 1): {"error": "ValueError: Ungrounded entity"}
- qwen3:8b / baseline / D08 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- gemini-helium / baseline / D01 (trial 1): provider error
- gemini-helium / prompt / D02 (trial 1): provider error
- gemini-helium / schema / D02 (trial 1): {"status": {"expected": null, "actual": "not_cancelled"}}
- gemini-helium / both / D02 (trial 1): {"status": {"expected": null, "actual": "not_cancelled"}}
- gemini-helium / schema / D03 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- gemini-helium / prompt / D03 (trial 1): provider error
- gemini-helium / both / D04 (trial 1): provider error
- gemini-helium / compact / D04 (trial 1): provider error
- qwen3:8b / baseline / F01 (trial 1): {"city": {"expected": "Bursa", "actual": null}}
- qwen3:8b / prompt / F01 (trial 1): {"city": {"expected": "Bursa", "actual": null}}
- qwen3:8b / baseline / F05 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 5, "actual": null}, "category": {"expected": "Kitap", "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Bursa", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F06 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F07 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "order_count", "actual": null}, "year": {"expected": 2025, "actual": null}, "month": {"expected": 7, "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Ankara", "actual": null}, "status": {"expected": "delivered", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": [], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F08 (trial 1): {"action": {"expected": "query", "actual": "clarify"}, "metric": {"expected": "net_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "category": {"expected": "Kitap", "actual": null}, "include_descendants": {"expected": false, "actual": null}, "city": {"expected": "Antalya", "actual": null}, "include_deleted_customers": {"expected": false, "actual": null}, "group_by": {"expected": ["month"], "actual": null}, "sort": {"expected": "none", "actual": null}, "refund_basis": {"expected": "return_date", "actual": null}}
- qwen3:8b / baseline / F09 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- qwen3:8b / prompt / F09 (trial 1): {"action": {"expected": "query", "actual": "unsupported"}, "metric": {"expected": "gross_revenue", "actual": null}, "year": {"expected": 2025, "actual": null}, "group_by": {"expected": ["city"], "actual": []}}
- gemini-helium / baseline / F01 (trial 1): provider error
- gemini-helium / prompt / F01 (trial 1): provider error
- gemini-helium / prompt / F02 (trial 1): provider error
