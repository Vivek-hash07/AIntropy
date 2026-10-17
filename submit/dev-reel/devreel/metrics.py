"""Flag recall, length accuracy, cite accuracy, guardrail pass rate."""

from __future__ import annotations


def score(cases: list[dict], guardrails: list[dict]) -> dict:
    planted = found = extra = 0
    verdict_hit = second_hit = cite_hit = 0
    for case in cases:
        expected = set(case["planted"])
        got = set(case["failed"])
        planted += len(expected)
        found += len(got & expected)
        extra += len(got - expected)
        if case["expected_verdict"] == case["verdict"]:
            verdict_hit += 1
        if case["expected_seconds"] == case["seconds"]:
            second_hit += 1
        if case["expected_cites"] == case["cites"]:
            cite_hit += 1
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
        "second_accuracy": round(second_hit / count, 3),
        "cite_accuracy": round(cite_hit / count, 3),
        "guardrail_checks": len(guardrails),
        "guardrail_pass_rate": round((guard_hit / len(guardrails)) if guardrails else 1.0, 3),
        "cost_usd": 0.0,
    }


def ships(metrics: dict) -> bool:
    """Fixed before the run. A reel that misses its length or a cite does not ship."""
    return (
        metrics["fault_recall"] == 1.0
        and metrics["fault_precision"] == 1.0
        and metrics["verdict_accuracy"] == 1.0
        and metrics["second_accuracy"] == 1.0
        and metrics["cite_accuracy"] == 1.0
        and metrics["guardrail_pass_rate"] == 1.0
    )
