"""One check: plan, fetch, probe, reason, guard, sink."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from site_health.fetch import follow, get_small
from site_health.guard import redact, refuse_target
from site_health.hooks import emit, run_probe
from site_health.probes import Ctx, assess
from site_health.reason import explain
from site_health.taxonomy import BODY_CAP, FETCH_TIMEOUT, PROBE_ORDER, Finding


@dataclass
class Config:
    require_tls: bool = True
    allow_loopback: bool = False
    reasoner: str = "local"
    extra_probes: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])
    targets: list[str] = field(default_factory=list)
    base: str = "."

    @classmethod
    def load(cls, path: str | None) -> "Config":
        cfg = cls()
        if not path:
            cfg.base = str(Path.cwd())
            return cfg
        import json

        file = Path(path)
        data = json.loads(file.read_text(encoding="utf-8"))
        cfg.base = str(file.resolve().parent)
        for key in ("require_tls", "allow_loopback", "reasoner", "extra_probes", "sinks", "targets"):
            if key in data:
                setattr(cfg, key, data[key])
        return cfg


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _refused(url: str, reason: str, started: float) -> dict:
    return {
        "target": url,
        "final_url": None,
        "verdict": "refused",
        "summary": reason,
        "actions": [],
        "findings": [],
        "plan": {"probes": [], "reasoner": "local", "require_tls": True},
        "reasoner": "local",
        "reasoner_note": None,
        "guard": {"ok": True, "notes": [reason]},
        "cost": {"usd": 0.0, "tokens": 0, "model": None},
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "checked_at": _now(),
        "fetched": [],
    }


def run_check(url: str, config: Config, *, emit_sinks: bool = True, complete=None) -> dict:
    started = time.perf_counter()
    reason = refuse_target(url, allow_loopback=config.allow_loopback)
    if reason:
        report = redact(_refused(url, reason, started))
        if emit_sinks:
            emit(report, config.sinks, Path(config.base))
        return report

    page = follow(
        url,
        allow_loopback=config.allow_loopback,
        timeout=FETCH_TIMEOUT,
        body_cap=BODY_CAP,
    )
    fetched = list(page.fetched)

    def fetch_one(target: str):
        fetched.append(target)
        return get_small(target, allow_loopback=config.allow_loopback, timeout=FETCH_TIMEOUT)

    ctx = Ctx(
        page=page,
        allow_loopback=config.allow_loopback,
        require_tls=config.require_tls,
        fetch=fetch_one,
        fetched=[],
    )
    findings = assess(page, ctx)
    notes: list[str] = []
    base = Path(config.base)
    for spec in config.extra_probes:
        try:
            found = run_probe(spec, ctx, base)
        except Exception as exc:
            notes.append(f"probe {spec} failed ({type(exc).__name__})")
            continue
        if not isinstance(found, Finding):
            notes.append(f"probe {spec} did not return a finding")
            continue
        findings.append(found)
    note = explain(findings, config.reasoner, complete=complete)
    guard_notes = list(notes) + list(note["guard_notes"])
    report = {
        "target": url,
        "final_url": page.final_url,
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "findings": [item.to_dict() for item in findings],
        "plan": {
            "probes": [item.id for item in findings] or list(PROBE_ORDER),
            "reasoner": config.reasoner,
            "require_tls": config.require_tls,
        },
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard": {"ok": True, "notes": guard_notes},
        "cost": note["cost"],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "checked_at": _now(),
        "fetched": list(dict.fromkeys(fetched)),
    }
    report = redact(report)
    if emit_sinks:
        sink_notes = emit(report, config.sinks, base)
        if sink_notes:
            report["guard"]["notes"].extend(sink_notes)
            report = redact(report)
    return report


def worst(verdicts: list[str]) -> str:
    rank = {"healthy": 0, "degraded": 1, "down": 2, "refused": 3}
    return max(verdicts, key=lambda name: rank.get(name, 0))
