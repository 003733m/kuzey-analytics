import json
import sys
import os
import subprocess
import tempfile

from pathlib import Path
from evaluation.synthetic_fixture import make_database

CASES = [
    ("S01", "2027 yılında brüt ciromuz nedir?", [[420]]),
    ("S02", "2027 yılında net ciromuz nedir?", [[270]]),
    ("S03", "2027 yılında kaç sipariş verildi?", [[4]]),
    ("S04", "2027 Nisan ayında kaç sipariş iptal edildi?", [[1]]),
    ("S05", "Satışta olmayan kaç ürün var?", [[1]]),
    ("S06", "Hiç sipariş vermemiş kaç müşterimiz var?", [[1]]),
    (
        "S07",
        "Atölye kategorisinin alt kategoriler dahil "
        "2027 cirosu nedir?",
        [[420]],
    ),
    (
        "S08",
        "2027 yılında iptal edilmemiş siparişlerin "
        "toplam kargo ücreti nedir?",
        [[50]],
    ),
    ("S09", "2027 yılında toplam kaç adet ürün iade edildi?", [[4]]),
    ("S10", "Nisan ayında kaç sipariş iptal edildi?", None),
]

with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)

    db = make_database(directory / "synthetic.db")

    questions = directory / "questions.json"
    output = directory / "results.json"

    questions.write_text(
        json.dumps(
            [
                {"id": case_id, "question": question}
                for case_id, question, _ in CASES
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    subprocess.run(
        [
            sys.executable,
            "ask.py",
            "--db", str(db),
            "--batch", str(questions),
            "--out", str(output),
        ],
        check=True,
        env={
            **os.environ,
            "OLLAMA_MODEL": os.getenv(
                "OLLAMA_MODEL", "qwen3:8b"
            ),
        },
    )

    results = {
        item["id"]: item
        for item in json.loads(
            output.read_text(encoding="utf-8")
        )
    }

    report = []

    for case_id, question, expected in CASES:
        result = results[case_id]

        passed = (
            result["rows"] == expected
            and bool(result["answer"])
        )

        if expected is None:
            passed = (
                passed
                and result["sql"] is None
                and "yıl" in result["answer"].casefold()
            )
        else:
            passed = (
                passed
                and result["sql"] is not None
            )

        report.append({
            **result,
            "expected_rows": expected,
            "passed": passed,
        })

        print("\n" + "=" * 60)
        print(case_id, question)
        print("Expected:", expected)
        print("Actual:", result["rows"])
        print("Answer:", result["answer"])
        print("PASS" if passed else "FAIL")

    total = sum(item["passed"] for item in report)

    print(f"\nSYNTHETIC SCORE: {total}/{len(CASES)}")

    Path("evaluation/synthetic_results.json").write_text(
        json.dumps(
            {
                "passed": total,
                "total": len(CASES),
                "results": report,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
