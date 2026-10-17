"""Flag recall, hour accuracy, reminder accuracy, guardrail pass rate."""

from __future__ import annotations


def score(cases: list[dict], guardrails: list[dict]) -> dict:
    planted = found = extra = 0
    verdict_hit = hour_hit = reminder_hit = 0
    for case in cases:
        expected = set(case["planted"])
        got = set(case["failed"])
        planted += len(expected)
        found += len(got & expected)
        extra += len(got - expected)
        if case["expected_verdict"] == case["verdict"]:
            verdict_hit += 1
        if case["expected_pay"] == case["pay"]:
            hour_hit += 1
        if set(case["expected_reminders"]) == set(case["reminders"]):
            reminder_hit += 1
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
        "hour_accuracy": round(hour_hit / count, 3),
        "reminder_accuracy": round(reminder_hit / count, 3),
        "guardrail_checks": len(guardrails),
        "guardrail_pass_rate": round((guard_hit / len(guardrails)) if guardrails else 1.0, 3),
        "cost_usd": 0.0,
    }


def ships(metrics: dict) -> bool:
    """Fixed before the run. A miss on the hours or the guardrails does not ship."""
    return (
        metrics["fault_recall"] == 1.0
        and metrics["fault_precision"] == 1.0
        and metrics["verdict_accuracy"] == 1.0
        and metrics["hour_accuracy"] == 1.0
        and metrics["reminder_accuracy"] == 1.0
        and metrics["guardrail_pass_rate"] == 1.0
    )
