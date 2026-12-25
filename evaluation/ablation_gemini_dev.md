# Intent and conversation ablation

Same questions, expected intents and controller; only the selected model/prompt/wire schema changes.
Raw first = first response; raw final = final response after existing retries. Calendar fields are evaluated after grounding.
Follow-up raw metric checks relation and changed fields; explicit filter removal is evaluated in merged state.
Grounded = exact intent match (or expected action), not SQL/result accuracy. API/provider errors excluded from semantic denominators and reported separately.
Fresh = extra paraphrases, not an independently hidden test set. Compact is an exploratory bundled representation change, not a factorial arm.

Run: gemini/gemini-helium; completed=False; suite=ac35add3aef6331f.

| Provider/model | Split | Variant | Raw first | Raw final | Grounded | API errors / attempted | LLM calls | Median s | Input / output tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| gemini/gemini-helium | dev | baseline | 2/2 (100.0%) | 2/2 (100.0%) | 2/2 (100.0%) | 1/3 | 2 | 1.579 | 3557 / 62 |
| gemini/gemini-helium | dev | prompt | 1/1 (100.0%) | 1/1 (100.0%) | 1/1 (100.0%) | 2/3 | 1 | 2.403 | 1977 / 87 |
| gemini/gemini-helium | dev | schema | 1/3 (33.3%) | 1/3 (33.3%) | 1/3 (33.3%) | 0/3 | 4 | 14.213 | 7379 / 520 |
| gemini/gemini-helium | dev | both | 2/3 (66.7%) | 2/3 (66.7%) | 2/3 (66.7%) | 1/4 | 3 | 7.725 | 6141 / 512 |
| gemini/gemini-helium | dev | compact | 3/3 (100.0%) | 3/3 (100.0%) | 3/3 (100.0%) | 1/4 | 3 | 5.471 | 5301 / 125 |

## Breakdown by task type

- gemini-helium / dev / baseline / standalone: grounded 2/2 (100.0%); raw first 2/2 (100.0%); no-model route 0.
- gemini-helium / dev / prompt / standalone: grounded 1/1 (100.0%); raw first 1/1 (100.0%); no-model route 0.
- gemini-helium / dev / schema / standalone: grounded 1/3 (33.3%); raw first 1/3 (33.3%); no-model route 0.
- gemini-helium / dev / both / standalone: grounded 2/3 (66.7%); raw first 2/3 (66.7%); no-model route 0.
- gemini-helium / dev / compact / standalone: grounded 3/3 (100.0%); raw first 3/3 (100.0%); no-model route 0.

## Failed cases

- gemini-helium / baseline / D01 (trial 1): provider error
- gemini-helium / prompt / D02 (trial 1): provider error
- gemini-helium / schema / D02 (trial 1): {"status": {"expected": null, "actual": "not_cancelled"}}
- gemini-helium / both / D02 (trial 1): {"status": {"expected": null, "actual": "not_cancelled"}}
- gemini-helium / schema / D03 (trial 1): {"error": "RuntimeError: Intent extraction failed. Stop reason: stop"}
- gemini-helium / prompt / D03 (trial 1): provider error
- gemini-helium / both / D04 (trial 1): provider error
- gemini-helium / compact / D04 (trial 1): provider error
