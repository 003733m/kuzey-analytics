"""Offline/online intent ablation for Kuzey Analytics; does not modify src/.
Run from the project root: python -m evaluation.intent_ablation --help
The suites measure intent/continuation accuracy, not final SQL execution accuracy.
"""
import argparse
import copy
import hashlib
import json
import os
import statistics
import time
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

VARIANTS = ("baseline", "prompt", "schema", "both", "compact")
DATE_FIELDS = {"year", "month", "date_from", "date_to"}
FILTERS = (
    "category", "include_descendants", "product", "customer", "city",
    "coupon_code", "return_reason", "status", "product_active",
    "include_deleted_customers", "refund_basis",
)
BOOL_FILTERS = {"include_descendants", "product_active", "include_deleted_customers"}

INTENT_ADDENDUM = """
SEMANTIC CONTRACT:
Extract requested meaning, NOT database availability. You have not executed a query;
never claim a period has no data. Query when a supported metric is unambiguous.
Clarify only when an essential metric or scope is genuinely ambiguous, e.g. unspecified
sales performance may mean revenue, quantity or number of orders.
'Customers in a city' is a city filter, NOT grouping by customer. Never omit an
explicitly requested city. A category filter is not a grouping dimension.
Never invent entity values, sorting, grouping, or limits.
Customers who have never placed an order -> customers_without_orders.
Customers with deleted accounts are excluded from customer counts by default.
Revenue without subtracting refunds -> gross_revenue; after refunds -> net_revenue.
Orders that reached the buyer -> order_count with status=delivered.
Products no longer on sale -> product_count with product_active=false.
Unused fields are optional or use their schema defaults.
"""
CONTEXT_ADDENDUM = """
CONVERSATION CONTRACT:
The previous intent is already established. Changing only a filter is sufficient to continue.
Do not ask the user to repeat an already known metric. Preserve unmentioned slots.
Example: previous gross_revenue; 'Peki sadece Konya'daki müşteriler için?'
-> relation=continue, city=Konya.
Example: previous city Konya; 'Bütün şehirler için?' -> relation=continue, city=null.
Python will remove a named filter when explicit removal evidence exists.
Never use clarify merely to restate a request. Use clarification only when essential
information is missing. For a standalone new topic, relation=new.
Null or omitted patch values do not overwrite established context.
"""


def q(metric, **slots):
    return {"action": "query", "metric": metric, **slots}


def case(id, question, expected, prior=None):
    return {"id": id, "question": question, "expected": expected, "prior": prior}


DEV = [
    case("D01", "Mart 2025 teki satışlarım nasıl?", {"action": "clarify"}),
    case("D02", "Mart 2025'te iadeleri düşmeden satıştan kaç lira elde ettik?",
         q("gross_revenue", year=2025, month=3)),
    case("D03", "Temmuz 2025 boyunca alıcıya ulaşan siparişlerimizin adedi kaç?",
         q("order_count", year=2025, month=7, status="delivered")),
    case("D04", "Ankara'daki müşterilerin 2025 Mayıs ayındaki iadeler sonrası cirosu nedir?",
         q("net_revenue", year=2025, month=5, city="Ankara")),
    case("D05", "2025 yılında satış miktarı bakımından ilk üç sıradaki ürünler hangileri?",
         q("units_sold", year=2025, group_by=["product"], sort="metric_desc", limit=3)),
    case("D06", "Hesabını silmemiş ve tek bir sipariş bile vermemiş kaç müşterimiz bulunuyor?",
         q("customers_without_orders")),
    case("D07", "Peki sadece İstanbul'daki müşteriler için?",
         q("gross_revenue", year=2025, city="İstanbul"), q("gross_revenue", year=2025)),
    case("D08", "Tüm şehirler için?", q("gross_revenue", year=2025),
         q("gross_revenue", year=2025, city="İstanbul")),
]
FRESH = [
    case("F01", "2025 Şubat ayında Bursa'da yaşayan müşterilerden kaç sipariş geldi?",
         q("order_count", year=2025, month=2, city="Bursa")),
    case("F02", "Kitap kategorisinin 2025 yılındaki brüt cirosu ne kadar?",
         q("gross_revenue", year=2025, category="Kitap")),
    case("F03", "2025 Nisan ayında kaç ayrı iade kaydı oluşturuldu?",
         q("return_count", year=2025, month=4)),
    case("F04", "Şu an müşterilerin satın alabileceği kaç farklı ürün var?",
         q("product_count", product_active=True)),
    case("F05", "Peki aynı metrik sadece Bursa'daki müşteriler için?",
         q("net_revenue", year=2025, month=5, category="Kitap", city="Bursa"),
         q("net_revenue", year=2025, month=5, category="Kitap")),
    case("F06", "Bütün şehirler için?", q("gross_revenue", year=2025),
         q("gross_revenue", year=2025, city="Ankara")),
    case("F07", "Bu kez Ankara'daki müşterilere ait olanlar?",
         q("order_count", year=2025, month=7, status="delivered", city="Ankara"),
         q("order_count", year=2025, month=7, status="delivered")),
    case("F08", "Sadece Antalya'daki müşterilerle sınırlayalım.",
         q("net_revenue", year=2025, category="Kitap", group_by=["month"], city="Antalya"),
         q("net_revenue", year=2025, category="Kitap", group_by=["month"])),
    case("F09", "2025 yılında şehir bazında brüt ciro dağılımını göster.",
         q("gross_revenue", year=2025, group_by=["city"])),
    case("F10", "En başarılı ürünümüz hangisi?", {"action": "clarify"}),
]


class GeminiProvider:
    def __init__(self, model):
        self.model = model
        if not os.getenv("GEMINI_API_KEY"):
            raise RuntimeError("GEMINI_API_KEY is not configured.")

    def generate(self, system_prompt, user_prompt, response_schema):
        from src.providers.base import LLMResult
        start = time.perf_counter()
        config = {
            "temperature": 0, "maxOutputTokens": 1536,
            "responseMimeType": "application/json",
            "responseJsonSchema": response_schema,
        }
        # Optional model-specific setting, same for every Gemini variant.
        thinking = os.getenv("ABLATION_GEMINI_THINKING", "LOW")
        if thinking.upper() != "OFF":
            config["thinkingConfig"] = {"thinkingLevel": thinking}
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": config,
        }
        model = self.model.removeprefix("models/")
        if not all(c.isalnum() or c in "-_." for c in model):
            raise ValueError("Unexpected Gemini model name")
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(payload).encode(),
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"],
                     "Content-Type": "application/json"},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    data = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                body = exc.read().decode(errors="replace")
                body = body.replace(os.environ["GEMINI_API_KEY"], "[redacted]")
                if exc.code not in (429, 503) or attempt == 2:
                    raise RuntimeError(f"Gemini HTTP {exc.code}: {body[:700]}") from None
                # No long quota loops; final HTTP errors are infrastructure failures.
                time.sleep(1.5 * (2 ** attempt))
        candidates = data.get("candidates") or []
        candidate = candidates[0] if candidates else {}
        content = "".join(
            part.get("text", "") for part in candidate.get("content", {}).get("parts", [])
            if not part.get("thought", False)
        )
        usage = data.get("usageMetadata", {})
        return LLMResult(
            content=content, model=self.model, latency_seconds=time.perf_counter() - start,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            done_reason={"STOP": "stop", "MAX_TOKENS": "length"}.get(
                candidate.get("finishReason"), candidate.get("finishReason") or "no_candidate"),
        )


def compact_schema(original):
    """Experimental sparse filter representation; separate from the factorial."""
    source = original["properties"]
    route = "relation" if "relation" in source else "action"
    fields = {k: copy.deepcopy(source[k]) for k in (route, "metric", "group_by", "sort", "limit", "message") if k in source}
    # Original Pydantic enum definitions/constraints are retained for these fields.
    allowed = [k for k in FILTERS if k in source]
    fields["filters"] = {
        "type": "array", "maxItems": len(allowed),
        "items": {"type": "object", "additionalProperties": False,
                  "properties": {"field": {"type": "string", "enum": allowed},
                                 "value": {"anyOf": [{"type": "string"}, {"type": "boolean"}]}},
                  "required": ["field", "value"]},
    }
    if route == "relation":
        fields["remove_filters"] = {
            "type": "array", "items": {"type": "string", "enum": allowed},
            "maxItems": len(allowed),
        }
    schema = {"type": "object", "properties": fields, "required": [route], "additionalProperties": False}
    if "$defs" in original:
        schema["$defs"] = copy.deepcopy(original["$defs"])
    return schema


def compact_decode(content, original):
    body = json.loads(content)
    if not isinstance(body, dict):
        raise ValueError("Expected an object")
    route = "relation" if "relation" in original["properties"] else "action"
    allowed_top = {route, "metric", "group_by", "sort", "limit", "message", "filters"}
    if route == "relation":
        allowed_top.add("remove_filters")
    if set(body) - allowed_top or route not in body:
        raise ValueError("Unexpected compact output fields")
    decoded = {k: v for k, v in body.items() if k not in {"filters", "remove_filters"}}
    entries = body.get("filters", [])
    removals = body.get("remove_filters", [])
    if not isinstance(entries, list) or not isinstance(removals, list):
        raise ValueError("Invalid compact filter list")
    allowed = set(FILTERS) & set(original["properties"])
    for item in entries:
        if not isinstance(item, dict) or set(item) != {"field", "value"}:
            raise ValueError("Invalid compact filter")
        k, v = item["field"], item["value"]
        if k not in allowed or k in decoded:
            raise ValueError("Unknown or repeated filter")
        if (k in BOOL_FILTERS and type(v) is not bool) or (k not in BOOL_FILTERS and not isinstance(v, str)):
            raise ValueError("Incorrect filter value type")
        decoded[k] = v
    for k in removals:
        if k not in allowed or k in decoded:
            raise ValueError("Unknown or conflicting removed filter")
        decoded[k] = None  # existing merge logic independently verifies clear evidence
    return decoded


class ExperimentProvider:
    def __init__(self, provider, variant):
        self.base = provider
        self.model = provider.model
        self.variant = variant
        self.calls = []

    def generate(self, system_prompt, user_prompt, response_schema):
        original = copy.deepcopy(response_schema)
        schema = copy.deepcopy(original)
        route = "relation" if "relation" in schema["properties"] else "action"
        if self.variant in ("prompt", "both"):
            system_prompt += CONTEXT_ADDENDUM if route == "relation" else INTENT_ADDENDUM
        if self.variant in ("schema", "both"):
            schema["required"] = list(schema["properties"])
        if self.variant == "compact":
            schema = compact_schema(original)
            # Representation and matching instructions are a bundled exploratory arm.
            system_prompt += (CONTEXT_ADDENDUM if route == "relation" else INTENT_ADDENDUM)
            system_prompt += """
WIRE FORMAT OVERRIDE: Do not emit individual top-level filter fields.
Represent only explicitly mentioned filters in filters=[{"field":"city","value":"Ankara"}].
Boolean filters use JSON booleans. Omit irrelevant filters, grouping, sorting and limit.
For a continuation, use remove_filters=["city"] only if the user explicitly requests all cities.
No dates: Python handles those. Use action/relation as specified in the schema.
"""
        record = {"route": route, "schema_hash": digest(schema), "prompt_hash": digest(system_prompt)}
        self.calls.append(record)
        try:
            result = self.base.generate(system_prompt=system_prompt, user_prompt=user_prompt, response_schema=schema)
        except Exception as exc:
            record["provider_error"] = f"{type(exc).__name__}: {exc}"
            raise
        record.update(raw=result.content, latency_seconds=result.latency_seconds,
                      input_tokens=result.input_tokens, output_tokens=result.output_tokens,
                      stop_reason=result.done_reason)
        try:
            decoded = compact_decode(result.content, original) if self.variant == "compact" else json.loads(result.content)
            if not isinstance(decoded, dict):
                raise ValueError("Expected JSON object")
            record["decoded"] = decoded
        except (ValueError, TypeError, KeyError) as exc:
            record["decode_error"] = str(exc)
            if self.variant == "compact":
                return replace(result, content="")  # fail closed; normal planner may retry
            return result
        if self.variant == "compact":
            return replace(result, content=json.dumps(decoded, ensure_ascii=False))
        return result


def digest(value):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def normalized(intent):
    return intent.model_dump(mode="json", exclude={"message"})


def make_intent(fields):
    from src.intent import QueryIntent
    return QueryIntent.model_validate({**fields, **({"message": "Clarification required."} if fields["action"] != "query" else {})})


def differences(expected, actual, ignore=()):
    return {k: {"expected": v, "actual": actual.get(k)} for k, v in expected.items()
            if k not in ignore and v != actual.get(k)}


def raw_score(call, expected, prior):
    if not call or "provider_error" in call:
        return None, {}
    data = call.get("decoded")
    if not isinstance(data, dict):
        return False, {"json": "invalid or incomplete"}
    if prior is None:
        if expected["action"] != "query":
            diff = differences({"action": expected["action"], "metric": None}, data)
            if not isinstance(data.get("message"), str) or not data["message"].strip():
                diff["message"] = "missing clarification/refusal text"
            return not diff, diff
        defaults = normalized(make_intent({"action": "clarify"}))
        candidate = {**defaults, **data}
        # Dates deliberately excluded from wire schemas: scored at grounded stage.
        diff = differences(expected, candidate, DATE_FIELDS)
        extras = set(data) - (set(expected) | {"message"})
        if extras:
            diff["unexpected_fields"] = sorted(extras)
        return not diff, diff
    # Raw continuation is a patch. Null means no update; explicit removal is
    # deterministically inferred from text by production merge_intent.
    diff = differences({"relation": "continue"}, data)
    for key, value in expected.items():
        if key in DATE_FIELDS | {"action"}:
            continue
        old = prior.get(key)
        if value != old:
            if value is None:
                # Wire null and omission both leave removal to Python. Track clear
                # success in final merged intent, not as raw model responsibility.
                if data.get(key) is not None:
                    diff[key] = {"expected": None, "actual": data.get(key)}
            elif data.get(key) != value:
                diff[key] = {"expected": value, "actual": data.get(key)}
        elif data.get(key) is not None and data[key] != old:
            diff[key] = {"expected": old, "actual": data[key]}
    return not diff, diff


def run_case(item, split, trial, provider, engine, resolver):
    from src.conversation import ConversationState, merge_intent
    expected = normalized(make_intent(item["expected"]))
    prior_obj = make_intent(item["prior"]) if item["prior"] else None
    prior = normalized(prior_obj) if prior_obj else None
    result = dict(id=item["id"], split=split, trial=trial, variant=provider.variant,
                  kind="follow_up" if prior else "standalone", question=item["question"],
                  expected=expected, prior=prior)
    provider.calls.clear()
    start = time.perf_counter()
    actual, post_diff = None, {}
    try:
        if prior_obj:
            state = ConversationState(last_intent=prior_obj)
            decision = resolver.resolve(item["question"], state)
            result["decision"] = decision.model_dump(mode="json")
            if decision.mode == "follow_up":
                actual = normalized(merge_intent(state, decision, item["question"]))
            else:
                actual = {"action": decision.mode}
        else:
            intent, _ = engine.semantic.plan(item["question"])
            actual = normalized(intent)
        check = expected if expected["action"] == "query" else {"action": expected["action"]}
        post_diff = differences(check, actual)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        post_diff = {"error": result["error"]}
    calls = copy.deepcopy(provider.calls)
    infra = any("provider_error" in call for call in calls)
    first, first_diff = raw_score(calls[0] if calls else None, expected, prior)
    last, last_diff = raw_score(calls[-1] if calls else None, expected, prior)
    result.update(actual=actual, post_pass=actual is not None and not post_diff,
                  post_diff=post_diff, infra_error=infra, raw_first_pass=first,
                  raw_last_pass=last, raw_first_diff=first_diff, raw_last_diff=last_diff,
                  calls=calls, latency_seconds=round(time.perf_counter()-start, 4))
    return result


def summary(records):
    eligible = [r for r in records if not r["infra_error"]]
    raw_first = [r for r in eligible if r["raw_first_pass"] is not None]
    raw_last = [r for r in eligible if r["raw_last_pass"] is not None]
    calls = [c for r in eligible for c in r["calls"]]
    return dict(
        attempted=len(records), infrastructure_errors=len(records)-len(eligible),
        grounded_pass=sum(r["post_pass"] for r in eligible), grounded_total=len(eligible),
        raw_first_pass=sum(r["raw_first_pass"] for r in raw_first), raw_first_total=len(raw_first),
        raw_last_pass=sum(r["raw_last_pass"] for r in raw_last), raw_last_total=len(raw_last),
        deterministic=sum(not r["calls"] for r in eligible),
        llm_calls=len(calls),
        median_latency=round(statistics.median(r["latency_seconds"] for r in eligible), 3) if eligible else None,
        input_tokens=sum(c.get("input_tokens") or 0 for c in calls),
        output_tokens=sum(c.get("output_tokens") or 0 for c in calls),
    )


def fraction(p, n):
    return f"{p}/{n} ({p/n:.1%})" if n else "n/a"


def markdown(reports):
    lines = ["# Intent and conversation ablation", "",
             "Same questions, expected intents and controller; only the selected model/prompt/wire schema changes.",
             "Raw first = first response; raw final = final response after existing retries. Calendar fields are evaluated after grounding.",
             "Follow-up raw metric checks relation and changed fields; explicit filter removal is evaluated in merged state.",
             "Grounded = exact intent match (or expected action), not SQL/result accuracy. API/provider errors excluded from semantic denominators and reported separately.",
             "Fresh = extra paraphrases, not an independently hidden test set. Compact is an exploratory bundled representation change, not a factorial arm.", "",
             *[f"Run: {r['provider']}/{r['model']}; completed={r.get('completed', False)}; suite={r.get('suite_hash', 'unknown')}." for r in reports], "",
             "| Provider/model | Split | Variant | Raw first | Raw final | Grounded | API errors / attempted | LLM calls | Median s | Input / output tokens |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    failures = []
    for report in reports:
        for split in sorted({r["split"] for r in report["results"]}):
            for variant in VARIANTS:
                group = [r for r in report["results"] if r["split"] == split and r["variant"] == variant]
                if not group:
                    continue
                s = summary(group)
                lines.append(f"| {report['provider']}/{report['model']} | {split} | {variant} | "
                             f"{fraction(s['raw_first_pass'], s['raw_first_total'])} | "
                             f"{fraction(s['raw_last_pass'], s['raw_last_total'])} | "
                             f"{fraction(s['grounded_pass'], s['grounded_total'])} | "
                             f"{s['infrastructure_errors']}/{s['attempted']} | {s['llm_calls']} | "
                             f"{s['median_latency'] if s['median_latency'] is not None else 'n/a'} | "
                             f"{s['input_tokens']} / {s['output_tokens']} |")
                for kind in ("standalone", "follow_up"):
                    sub = [r for r in group if r["kind"] == kind]
                    if sub:
                        a = summary(sub)
                        failures.append(f"- {report['model']} / {split} / {variant} / {kind}: "
                                        f"grounded {fraction(a['grounded_pass'], a['grounded_total'])}; "
                                        f"raw first {fraction(a['raw_first_pass'], a['raw_first_total'])}; "
                                        f"no-model route {a['deterministic']}.")
    lines += ["", "## Breakdown by task type", "", *failures, "", "## Failed cases", ""]
    for report in reports:
        for r in report["results"]:
            if not r["post_pass"]:
                lines.append(f"- {report['model']} / {r['variant']} / {r['id']} (trial {r['trial']}): "
                             f"{'provider error' if r['infra_error'] else json.dumps(r['post_diff'], ensure_ascii=False)}")
    return "\n".join(lines) + "\n"


def save_report(report, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out)
    out.with_suffix(".md").write_text(markdown([report]), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("ollama", "gemini"), default="ollama")
    parser.add_argument("--model")
    parser.add_argument("--db", default="data/ecommerce_dev.db")
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--split", choices=("dev", "fresh", "all"), default="dev")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--compare", nargs="+", type=Path)
    parser.add_argument("--summary-out", type=Path, default=Path("evaluation/ablation_comparison.md"))
    args = parser.parse_args()
    if args.compare:
        reports = [json.loads(p.read_text(encoding="utf-8")) for p in args.compare]
        args.summary_out.parent.mkdir(parents=True, exist_ok=True)
        args.summary_out.write_text(markdown(reports), encoding="utf-8")
        print("Comparison:", args.summary_out)
        return
    variants = args.variants.split(",")
    if not variants or len(set(variants)) != len(variants) or any(v not in VARIANTS for v in variants):
        parser.error("Choose unique variants from " + ", ".join(VARIANTS))
    if not 1 <= args.repeat <= 10:
        parser.error("--repeat must be 1..10")
    from src.engine import AnalyticsEngine
    from src.conversation import ConversationResolver
    if args.provider == "gemini":
        model = args.model or os.environ.get("GEMINI_MODEL")
        if not model:
            parser.error("Provide --model or GEMINI_MODEL for Gemini.")
        base = GeminiProvider(model)
    else:
        from src.providers.local import OllamaProvider
        model = args.model or os.environ.get("OLLAMA_MODEL", "qwen3:8b")
        base = OllamaProvider(model=model)
    splits = {"dev": DEV, "fresh": FRESH}
    selected = list(splits) if args.split == "all" else [args.split]
    out = args.out or Path(f"evaluation/ablation_{args.provider}_{args.split}_{int(time.time())}.json")
    if out.exists():
        parser.error(f"Output exists: {out}. Use a new path to preserve the previous run.")
    report = dict(provider=args.provider, model=model, variants=variants, splits=selected,
                  suite_hash=digest({s: splits[s] for s in selected}), repeat=args.repeat,
                  gemini_thinking=os.getenv("ABLATION_GEMINI_THINKING", "LOW") if args.provider=="gemini" else None,
                  db_sha256=hashlib.sha256(Path(args.db).read_bytes()).hexdigest(),
                  source_hashes={p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                                 for p in map(Path, ("src/intent.py", "src/grounding.py", "src/conversation.py", "src/engine.py", "src/providers/local.py"))
                                 if p.is_file()},
                  completed=False, results=[])
    print(f"Model: {model} | variants: {variants} | split: {args.split}", flush=True)
    # Interleave variants for each question to reduce order/cold start bias.
    wrappers = {v: ExperimentProvider(base, v) for v in variants}
    engines = {v: AnalyticsEngine(wrappers[v], args.db) for v in variants}
    resolvers = {v: ConversationResolver(wrappers[v]) for v in variants}
    try:
        consecutive_errors = 0
        for trial in range(1, args.repeat + 1):
            for split in selected:
                for index, item in enumerate(splits[split]):
                    shift = (index + trial - 1) % len(variants)
                    for v in variants[shift:] + variants[:shift]:
                        r = run_case(item, split, trial, wrappers[v], engines[v], resolvers[v])
                        report["results"].append(r)
                        status = "API ERROR" if r["infra_error"] else ("PASS" if r["post_pass"] else "FAIL")
                        print(f"{item['id']} | {v:8} | {status:9} | raw={r['raw_first_pass']} | {r['latency_seconds']:.2f}s", flush=True)
                        if not r["post_pass"]:
                            print(" ", json.dumps(r["post_diff"], ensure_ascii=False), flush=True)
                        save_report(report, out)
                        consecutive_errors = consecutive_errors + 1 if r["infra_error"] else 0
                        if consecutive_errors >= 3:
                            raise ConnectionError("Three consecutive provider errors; stopping partial run.")
        report["completed"] = True
    except ConnectionError as exc:
        print(str(exc))
    except KeyboardInterrupt:
        print("\nInterrupted; partial report saved.")
    finally:
        save_report(report, out)
    print("\n" + markdown([report]))
    print("Reports:", out, out.with_suffix(".md"))


if __name__ == "__main__":
    main()
