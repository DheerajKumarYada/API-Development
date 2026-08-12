#!/usr/bin/env python3
"""
Runs examples/eval_dataset.json against a running instance of the API and
prints a pass/fail summary comparing the model's `priority` output to the
hand-labeled `expected_priority`.

This is a lightweight sanity check for prompt-engineering quality, not a
rigorous eval framework - it's meant to catch obviously wrong behavior
(e.g. a one-word spam message getting scored HOT).

Usage:
    python examples/run_eval.py --url http://localhost:8000
"""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000", help="Base URL of the running API")
    parser.add_argument("--api-key", default=None, help="X-API-Key header value, if the API requires one")
    args = parser.parse_args()

    dataset_path = Path(__file__).parent / "eval_dataset.json"
    dataset = json.loads(dataset_path.read_text())

    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["X-API-Key"] = args.api_key

    passed = 0
    failed = 0
    results = []

    with httpx.Client(timeout=30.0) as client:
        for case in dataset["cases"]:
            start = time.perf_counter()
            resp = client.post(f"{args.url}/api/v1/lead/qualify", json=case["lead"], headers=headers)
            elapsed_ms = int((time.perf_counter() - start) * 1000)

            if resp.status_code != 200:
                failed += 1
                results.append((case["id"], "ERROR", f"HTTP {resp.status_code}: {resp.text[:200]}"))
                continue

            body = resp.json()
            actual_priority = body["qualification"]["priority"]
            actual_score = body["qualification"]["lead_score"]
            expected = case["expected_priority"]

            ok = actual_priority == expected
            passed += ok
            failed += not ok
            results.append(
                (
                    case["id"],
                    "PASS" if ok else "FAIL",
                    f"expected={expected} actual={actual_priority} score={actual_score} ({elapsed_ms}ms)",
                )
            )

    print(f"\n{'CASE':<12}{'RESULT':<8}DETAILS")
    print("-" * 70)
    for case_id, result, detail in results:
        print(f"{case_id:<12}{result:<8}{detail}")

    print("-" * 70)
    print(f"Passed {passed}/{passed + failed}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
