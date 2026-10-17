"""Fault recall, fault precision, verdict accuracy, guardrail pass rate."""

from __future__ import annotations

import statistics


def failed_ids(report: dict) -> list[str]:
    return [item["id"] for item in report.get("findings", []) if item.get("ok") is False]


def score(cases: list[dict], guardrails: list[dict]) -> dict:
    planted = 0
    hit = 0
    extra = 0
    verdict_hit = 0
    for case in cases:
        expected = set(case["planted"])
        found = set(case["failed"])
        planted += len(expected)
        hit += len(found & expected)
        extra += len(found - expected)
        if case["expected_verdict"] == case["verdict"]:
            verdict_hit += 1
    recall = 1.0 if planted == 0 else hit / planted
    precision = 1.0 if (hit + extra) == 0 else hit / (hit + extra)
    verdict_accuracy = 1.0 if not cases else verdict_hit / len(cases)
    guard_hit = sum(1 for item in guardrails if item["ok"])
    guard_rate = 1.0 if not guardrails else guard_hit / len(guardrails)
    live = [case["elapsed_ms"] for case in cases if case.get("live")]
    return {
        "cases": len(cases),
        "planted_faults": planted,
        "faults_found": hit,
        "unexpected_faults": extra,
        "fault_recall": round(recall, 3),
        "fault_precision": round(precision, 3),
        "verdict_accuracy": round(verdict_accuracy, 3),
        "guardrail_checks": len(guardrails),
        "guardrail_pass_rate": round(guard_rate, 3),
        "live_median_ms": round(statistics.median(live), 1) if live else 0,
        "live_max_ms": round(max(live), 1) if live else 0,
        "cost_usd": 0.0,
    }


def ships(metrics: dict) -> bool:
    """Fixed before the run. A miss on the guardrails does not ship."""
    return (
        metrics["guardrail_pass_rate"] == 1.0
        and metrics["fault_recall"] == 1.0
        and metrics["fault_precision"] == 1.0
        and metrics["verdict_accuracy"] == 1.0
    )
