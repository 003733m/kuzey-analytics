import argparse
import json
import os
import sys

from pathlib import Path

from src.engine import AnalyticsEngine, AnswerResult
from src.providers.local import OllamaProvider


def main():
    parser = argparse.ArgumentParser(
        description="Kuzey Market analytics assistant"
    )

    parser.add_argument("--db", required=True)

    mode = parser.add_mutually_exclusive_group(
        required=True
    )

    mode.add_argument("--question")
    mode.add_argument("--batch")

    parser.add_argument("--out")

    args = parser.parse_args()

    if args.batch and not args.out:
        parser.error("--batch requires --out")

    if not Path(args.db).is_file():
        parser.error("Database file does not exist.")

    provider = OllamaProvider(
        model=os.getenv("OLLAMA_MODEL", "qwen3:8b")
    )

    engine = AnalyticsEngine(provider, args.db)

    def run(question, question_id):
        try:
            result = engine.ask(question)

        except Exception as exc:
            print(
                f"Request failed: {type(exc).__name__}",
                file=sys.stderr,
            )

            result = AnswerResult(
                action="error",
                sql=None,
                rows=None,
                answer="Soru işlenirken bir hata oluştu.",
                route="error",
            )

        return result.to_record(question, question_id)

    if args.question is not None:
        print(json.dumps(
            run(args.question, "Q1"),
            ensure_ascii=False,
            indent=2,
        ))
        return

    questions = json.loads(
        Path(args.batch).read_text(encoding="utf-8")
    )

    if not isinstance(questions, list):
        parser.error("Batch input must be a JSON list.")

    for item in questions:
        if (
            not isinstance(item, dict)
            or "id" not in item
            or not isinstance(item.get("question"), str)
        ):
            parser.error(
                "Each batch item requires id and question."
            )

    output_path = Path(args.out)
    db_path = Path(args.db).resolve()

    protected_paths = [
        db_path,
        Path(args.batch),
        Path(str(db_path) + "-wal"),
        Path(str(db_path) + "-shm"),
        Path(str(db_path) + "-journal"),
    ]

    for protected in protected_paths:
        if (
            output_path.resolve() == protected.resolve()
            or (
                output_path.exists()
                and protected.exists()
                and output_path.samefile(protected)
            )
        ):
            parser.error(
                "Output must not overwrite database or input files."
            )

    results = [
        run(item["question"], item["id"])
        for item in questions
    ]

    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)

    output.write_text(
        json.dumps(
            results,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
