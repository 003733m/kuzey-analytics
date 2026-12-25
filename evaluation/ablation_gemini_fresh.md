# Intent and conversation ablation

Same questions, expected intents and controller; only the selected model/prompt/wire schema changes.
Raw first = first response; raw final = final response after existing retries. Calendar fields are evaluated after grounding.
Follow-up raw metric checks relation and changed fields; explicit filter removal is evaluated in merged state.
Grounded = exact intent match (or expected action), not SQL/result accuracy. API/provider errors excluded from semantic denominators and reported separately.
Fresh = extra paraphrases, not an independently hidden test set. Compact is an exploratory bundled representation change, not a factorial arm.

Run: gemini/gemini-helium; completed=False; suite=909b902b05a5e819.

| Provider/model | Split | Variant | Raw first | Raw final | Grounded | API errors / attempted | LLM calls | Median s | Input / output tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| gemini/gemini-helium | fresh | baseline | n/a | n/a | n/a | 1/1 | 0 | n/a | 0 / 0 |
| gemini/gemini-helium | fresh | prompt | n/a | n/a | n/a | 2/2 | 0 | n/a | 0 / 0 |

## Breakdown by task type

- gemini-helium / fresh / baseline / standalone: grounded n/a; raw first n/a; no-model route 0.
- gemini-helium / fresh / prompt / standalone: grounded n/a; raw first n/a; no-model route 0.

## Failed cases

- gemini-helium / baseline / F01 (trial 1): provider error
- gemini-helium / prompt / F01 (trial 1): provider error
- gemini-helium / prompt / F02 (trial 1): provider error
