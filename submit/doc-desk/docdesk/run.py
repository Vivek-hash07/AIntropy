"""One run: load the checkout, compare, explain, optionally write the edits."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from docdesk.check import apply_updates, evaluate
from docdesk.guard import redact
from docdesk.hooks import emit, load_object
from docdesk.load import Refused, read_repo
from docdesk.reason import explain
from docdesk.taxonomy import sort_flags, verdict_for


ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    repo: str = "examples/httpx_slice"
    reasoner: str = "local"
    extra_rules: list[str] = field(default_factory=list)
    sinks: list[str] = field(default_factory=lambda: ["stdout"])
    write: bool = False


def load_config(path: str | None, base: Path) -> Config:
    if not path:
        return Config()
    full = Path(path)
    if not full.is_absolute():
        full = base / full
    data = json.loads(full.read_text(encoding="utf-8"))
    known = set(Config.__dataclass_fields__)
    return Config(**{key: value for key, value in data.items() if key in known})


def _plugins(config: Config, base: Path) -> list:
    plugins = []
    for spec in config.extra_rules:
        obj = load_object(spec, base)

        def _plugin(files, obj=obj):
            if hasattr(obj, "run"):
                return obj.run(files)
            return obj(files)

        plugins.append(_plugin)
    return plugins


def run(config: Config, base: Path, *, files=None, complete=None) -> dict:
    repo = Path(config.repo)
    if not repo.is_absolute():
        repo = base / repo
    if files is None:
        files = read_repo(repo)
    sheet = evaluate(files, _plugins(config, base))
    ordered = sort_flags(sheet.flags)
    note = explain(ordered, config.reasoner, complete=complete)
    report = {
        "repo": config.repo,
        "verdict": note["verdict"],
        "summary": note["summary"],
        "actions": note["actions"],
        "flags": [item.to_dict() for item in ordered],
        "updates": sheet.updates,
        "symbols": [item.signature for item in sheet.symbols if not item.name.startswith("_")],
        "reasoner": note["reasoner"],
        "reasoner_note": note["reasoner_note"],
        "guard_notes": note["guard_notes"],
        "cost": note["cost"],
        "wrote": [],
    }
    report = redact(report)
    if note["verdict"] != verdict_for(ordered):
        raise Refused("the verdict drifted from the flags")
    if config.write:
        report["wrote"] = _write(repo, files, sheet.updates)
    notes = emit(report, config.sinks, base)
    if notes:
        report = dict(report)
        report["guard_notes"] = list(report["guard_notes"]) + notes
    return report


def answer(config: Config, base: Path, query: str) -> dict | None:
    from docdesk.index import ask

    repo = Path(config.repo)
    if not repo.is_absolute():
        repo = base / repo
    files = read_repo(repo)
    sheet = evaluate(files, [])
    return ask(sheet.symbols, query)


def _write(repo: Path, files: list[tuple[str, str]], updates: list[dict]) -> list[str]:
    if not updates or not repo.is_dir():
        return []
    root = repo.resolve()
    written = []
    for path, text in apply_updates(files, updates):
        if not path.endswith((".md", ".rst")):
            continue
        target = (root / path).resolve()
        if root != target and root not in target.parents:
            continue
        original = next(body for name, body in files if name == path)
        if text == original:
            continue
        target.write_text(text, encoding="utf-8")
        written.append(path)
    return written
