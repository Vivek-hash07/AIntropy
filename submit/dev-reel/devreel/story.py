"""Build the five beats from the passages the ranker returned.

Narration is copied out of a retrieved passage. It is not written from the
rest of the file. A command that is not python, pip, make, or uv is refused
and is not copied onto a shot.
"""

from __future__ import annotations

import re

from devreel.index import passages_for, ranked
from devreel.taxonomy import SHOT_SECONDS, Flag, Passage, Sheet, make_flag


SAFE = re.compile(r"^(?:python|pip|make|uv)(?:\s|$)")
UNSAFE = re.compile(r"(?:^|[;&|]\s*)(?:curl|wget|sudo|rm|chmod|dd)\b|\|\s*sh\b", re.I)
BASH = re.compile(r"```(?:bash|sh|shell|console)\s*\n(.*?)```", re.S | re.I)
PYTHON = re.compile(r"```python\s*\n(.*?)```", re.S | re.I)
CALL = re.compile(r"[A-Za-z_][\w]*\.[A-Za-z_][\w]*\([^)\n]*\)")
MISSING = "Not in the retrieved passages."


def first_sentence(text: str, limit: int = 24) -> str:
    kept = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("```"):
            break
        kept.append(stripped)
    body = " ".join(" ".join(kept).split())
    if not body:
        return ""
    match = re.match(r"(.+?[.!?])(?:\s|$)", body)
    sentence = match.group(1) if match else body
    return " ".join(sentence.split()[:limit])


def _top(passages: list[Passage], beat: str, n: int = 3) -> list[Passage]:
    return [item for item, score in ranked(passages, beat)[:n] if score > 0]


def _bash_lines(text: str) -> list[str]:
    lines = []
    for block in BASH.findall(text):
        for line in block.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
    return lines


def _calls(text: str) -> list[str]:
    found = []
    for block in PYTHON.findall(text):
        for line in block.splitlines():
            match = CALL.search(line.strip())
            if match:
                found.append(match.group(0).strip())
    return found


def _shot(shot_id: str, narration: str, cite: str) -> dict:
    return {
        "id": shot_id,
        "seconds": SHOT_SECONDS[shot_id],
        "narration": narration,
        "cite": cite,
        "grounded": bool(cite),
    }


def evaluate(files: list[tuple[str, str]], plugins: list) -> Sheet:
    passages = passages_for(files)
    known = {item.id for item in passages}
    flags: list[Flag] = []

    identity_hits = _top(passages, "identity", 1)
    identity_text = first_sentence(identity_hits[0].text) if identity_hits else ""
    if identity_text:
        identity = _shot("identity", identity_text, identity_hits[0].id)
    else:
        identity = _shot("identity", MISSING, "")
        flags.append(make_flag("identity", "ungrounded_identity", "no retrieved sentence"))

    run_hits = _top(passages, "run")
    command = ""
    command_cite = ""
    unsafe = False
    for passage in run_hits:
        for line in _bash_lines(passage.text):
            if UNSAFE.search(line):
                unsafe = True
                continue
            if not command and SAFE.match(line):
                command = line
                command_cite = passage.id
    if unsafe:
        flags.append(make_flag("run", "unsafe_command", "refused a command that is not python, pip, make, or uv"))
    if command:
        run = _shot("run", command, command_cite)
    else:
        run = _shot("run", MISSING, "")
        flags.append(make_flag("run", "ungrounded_run", "no retrieved command"))

    api_hits = _top(passages, "api")
    call = ""
    call_cite = ""
    for passage in api_hits:
        found = _calls(passage.text)
        if found:
            call = found[0]
            call_cite = passage.id
            break
    if call:
        api = _shot("api", call, call_cite)
    else:
        api = _shot("api", MISSING, "")
        flags.append(make_flag("api", "ungrounded_api", "no retrieved call"))

    limit_hits = _top(passages, "limit", 1)
    limit_text = ""
    limit_cite = ""
    if limit_hits and "limit" in limit_hits[0].text.lower():
        limit_text = first_sentence(limit_hits[0].text)
        limit_cite = limit_hits[0].id if limit_text else ""
    if limit_text:
        limit = _shot("limit", limit_text, limit_cite)
    else:
        limit = _shot("limit", MISSING, "")
        flags.append(make_flag("limit", "ungrounded_limit", "no retrieved limit"))

    close = _shot("close", "Run the cited command, then read the file it came from.", run["cite"])
    shots = [identity, run, api, limit, close]

    for plugin in plugins:
        extra = plugin(passages) or []
        for item in extra:
            shot = {
                "id": str(item.get("id") or "extra"),
                "seconds": int(item.get("seconds") or 0),
                "narration": str(item.get("narration") or ""),
                "cite": str(item.get("cite") or ""),
                "grounded": bool(item.get("cite")) and str(item.get("cite")) in known,
            }
            if shot["cite"] and shot["cite"] not in known:
                flags.append(make_flag(shot["id"], "unstated", "cite is not a retrieved passage"))
                shot["narration"] = MISSING
                shot["cite"] = ""
                shot["grounded"] = False
            shots.append(shot)

    total = sum(int(item["seconds"]) for item in shots)
    if total > 60:
        flags.append(make_flag("reel", "over_time", f"{total} seconds"))
    return Sheet(shots=shots, flags=flags, passages=passages, total_seconds=total)
