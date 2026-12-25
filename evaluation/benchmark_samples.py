import json
import math

from src.planner import SQLPlanner
from src.providers.local import OllamaProvider
from src.executor import SecureExecutor


DB = "data/ecommerce_dev.db"

provider = OllamaProvider()
planner = SQLPlanner(provider, DB)
executor = SecureExecutor(DB)

with open("data/sample_questions.json", encoding="utf-8") as f:
    questions = json.load(f)


def values_match(actual, expected):
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(
            actual, expected,
            rel_tol=0,
            abs_tol=0.01
        )
    return actual == expected


def rows_match(actual, expected):
    if len(actual) != len(expected):
        return False

    for actual_row, expected_row in zip(actual, expected):
        if len(actual_row) != len(expected_row):
            return False

        if not all(
            values_match(a, e)
            for a, e in zip(actual_row, expected_row)
        ):
            return False

    return True


passed = 0
latencies = []

print("MODEL:", provider.model)

for question in questions:
    print("\n" + "=" * 60)
    print("ID:", question["id"])
    print("Level:", question["level"])
    print("Question:", question["question"])

    try:
        plan, inference = planner.plan(question["question"])

        latencies.append(inference.latency_seconds)

        print("Plan:", plan.model_dump_json(indent=2))
        print("Input tokens:", inference.input_tokens)
        print("Output tokens:", inference.output_tokens)
        print("Latency:", round(inference.latency_seconds, 2))
        print("Stop reason:", inference.done_reason)

        if "expected_behavior" in question:
            success = (
                plan.action == "refuse"
                and not plan.sql
            )

            print("Expected:", question["expected_behavior"])
            print("Actual:", plan.message)
            print("Note: Review read-only explanation manually.")

        else:
            if plan.action != "query" or not plan.sql:
                print("FAIL: Incorrect action")
                continue

            result = executor.execute(plan.sql)

            print("Expected:", question["expected_rows"])
            print("Actual:", result.rows)
            print("Expected columns:", question["columns"])
            print("Actual columns:", result.columns)
            print("Execution latency:", result.latency_seconds)

            success = rows_match(
                result.rows,
                question["expected_rows"]
            )

        if success:
            print("PASS")
            passed += 1
        else:
            print("FAIL")

    except Exception as exc:
        print("FAIL:", type(exc).__name__, str(exc))

print("\n" + "=" * 60)
print("MODEL:", provider.model)
print(f"Automated score: {passed}/{len(questions)}")

if latencies:
    print("Mean latency:", round(
        sum(latencies) / len(latencies), 2
    ))

if len(latencies) > 1:
    print("Mean latency excluding first:", round(
        sum(latencies[1:]) / len(latencies[1:]), 2
    ))
