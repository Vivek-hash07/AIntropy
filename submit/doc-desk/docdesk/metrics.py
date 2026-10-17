"""Flag recall, update accuracy, guardrail pass rate."""

from __future__ import annotations


def _updates_match(expected: list[dict], got: list[dict]) -> bool:
    left = sorted(expected, key=lambda item: (item["file"], item["symbol"], item["old"]))
    right = sorted(got, key=lambda item: (item["file"], item["symbol"], item["old"]))
    return left == right


def score(cases: list[dict], guardrails: list[dict]) -> dict:
    planted = found = extra = 0
    verdict_hit = update_hit = 0
    for case in cases:
        expected = set(case["planted"])
        got = set(case["failed"])
        planted += len(expected)
        found += len(got & expected)
        extra += len(got - expected)
        if case["expected_verdict"] == case["verdict"]:
            verdict_hit += 1
        if _updates_match(case["expected_updates"], case["updates"]):
            update_hit += 1
    count = len(cases) or 1
    recall = 1.0 if planted == 0 else found / planted
    precision = 1.0 if (found + extra) == 0 else found / (found + extra)
    guard_hit = sum(1 for item in guardrails if item["ok"])
    return {
        "cases": len(cases),
        "planted_faults": planted,
        "faults_found": found,
        "unexpected_faults": extra,
        "fault_recall": round(recall, 3),
        "fault_precision": round(precision, 3),
        "verdict_accuracy": round(verdict_hit / count, 3),
        "update_accuracy": round(update_hit / count, 3),
        "guardrail_checks": len(guardrails),
        "guardrail_pass_rate": round((guard_hit / len(guardrails)) if guardrails else 1.0, 3),
        "cost_usd": 0.0,
    }


def ships(metrics: dict) -> bool:
    """Fixed before the run. A bad edit, or a guardrail miss, does not ship."""
    return (
        metrics["fault_recall"] == 1.0
        and metrics["fault_precision"] == 1.0
        and metrics["verdict_accuracy"] == 1.0
        and metrics["update_accuracy"] == 1.0
        and metrics["guardrail_pass_rate"] == 1.0
    )
