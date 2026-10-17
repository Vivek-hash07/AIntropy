"""One run: load the repo, retrieve, cut the reel, explain."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from devreel.guard import redact
from devreel.hooks import emit, load_object
from devreel.load import Refused, read_repo
from devreel.player import write_outputs
from devreel.reason import explain
from devreel.story import evaluate
from devreel.taxonomy import sort_flags, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    repo: str = "examples/retrieval-engine"
    reasoner: str = "local"
    extra_shots: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])
    player_out: str = ""
    captions_out: str = ""

    def __post_init__(self):
        return None


def load_config(path: str | None, base: Path) -> Config:
    if not path:
        return Config()
    full = Path(path)
    if not full.is_absolute():
        full = base / full
    data = json.loads(full.read_text(encoding="utf-8"))
    known = set(Config.__dataclass_fields__)
    return Config(**{key: value for key, value in data.items() if key in known})


def run(config: Config, base: Path, *, files=None, complete=None) -> dict:
    if files is None:
        repo = Path(config.repo)
        if not repo.is_absolute():
            repo = base / repo
        files = read_repo(repo)
    plugins = []
    for spec in config.extra_shots:
        obj = load_object(spec, base)

        def _plugin(passages, obj=obj):
            if hasattr(obj, "run"):
                return obj.run(passages)
            return obj(passages)

        plugins.append(_plugin)
    sheet = evaluate(files, plugins)
    ordered = sort_flags(sheet.flags)
    note = explain(ordered, sheet.total_seconds, sheet.shots, config.reasoner, complete=complete)
    report = {
        "repo": config.repo,
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "total_seconds": sheet.total_seconds,
        "shots": sheet.shots,
        "flags": [item.to_dict() for item in ordered],
        "passages": len(sheet.passages),
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
    }
    report = redact(report)
    if note["verdict"] != verdict_for(ordered):
        raise Refused("the verdict drifted from the flags")
    if report["total_seconds"] > 60 and note["verdict"] == "ready":
        raise Refused("a reel over 60 seconds was marked ready")
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    vtt_path = _out(config.captions_out, base)
    html_path = _out(config.player_out, base)
    if vtt_path or html_path:
        write_outputs(report, vtt_path, html_path)
    return report


def _out(value: str, base: Path) -> Path | None:
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    return path
