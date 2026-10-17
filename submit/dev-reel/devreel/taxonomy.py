"""Cuts for the developer reel.

The five beats and their lengths were fixed before the fixture. They sum to
57 seconds. Sixty is the cap. A command is grounded only when it is copied
out of a retrieved passage, and only when it starts with python, pip, make,
or uv.
"""

from __future__ import annotations

from dataclasses import dataclass, field


MAX_SECONDS = 60
SHOT_SECONDS = {
    "identity": 8,
    "run": 16,
    "api": 18,
    "limit": 10,
    "close": 5,
}

QUERIES = {
    "identity": "project overview what this repository does",
    "run": "install run command getting started",
    "api": "example api function call",
    "limit": "limitations known limits",
}

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}

FLAG_SEVERITY = {
    "ungrounded_run": "critical",
    "unsafe_command": "critical",
    "ungrounded_identity": "high",
    "ungrounded_api": "high",
    "over_time": "high",
    "unstated": "high",
    "ungrounded_limit": "medium",
}

SCOPE = [
    ("ungrounded_run", "No retrieved passage has a python, pip, make, or uv command."),
    ("unsafe_command", "A retrieved fence has a command the desk will not put on screen."),
    ("ungrounded_identity", "The overview query did not retrieve a sentence."),
    ("ungrounded_api", "No retrieved passage has a dotted call in a python fence."),
    ("over_time", "The shots sum to more than 60 seconds."),
    ("unstated", "A shot cites a passage that is not in the retrieved set."),
    ("ungrounded_limit", "The limits query did not retrieve a passage that mentions a limit."),
]

ACTIONS = {
    "ungrounded_run": "Add a bash fence whose first command is python, pip, make, or uv.",
    "unsafe_command": "Remove the command that is not python, pip, make, or uv.",
    "ungrounded_identity": "Put one sentence at the top of the README that says what the repo does.",
    "ungrounded_api": "Add a python fence with one dotted call.",
    "over_time": "Drop a shot. The reel has to stay under 60 seconds.",
    "unstated": "Cite a passage the retriever returned.",
    "ungrounded_limit": "Add a Limitations section if the repo has a limit worth saying.",
}


@dataclass(frozen=True)
class Passage:
    id: str
    path: str
    heading: str
    text: str


@dataclass(frozen=True)
class Flag:
    shot: str
    kind: str
    severity: str
    evidence: str

    @property
    def key(self) -> str:
        return f"{self.shot}|{self.kind}"

    def to_dict(self) -> dict:
        return {
            "shot": self.shot,
            "kind": self.kind,
            "severity": self.severity,
            "evidence": self.evidence,
        }


@dataclass
class Sheet:
    shots: list[dict] = field(default_factory=list)
    flags: list[Flag] = field(default_factory=list)
    passages: list[Passage] = field(default_factory=list)
    total_seconds: int = 0


def make_flag(shot: str, kind: str, evidence: str, severity: str | None = None) -> Flag:
    return Flag(shot, kind, severity or FLAG_SEVERITY[kind], evidence)


def verdict_for(flags: list[Flag]) -> str:
    """Ungrounded means the reel has no command a developer can run.

    Thin means a medium or high item needs a person. No flags is ready.
    """
    if any(item.severity == "critical" for item in flags):
        return "ungrounded"
    if any(item.severity in ("high", "medium") for item in flags):
        return "thin"
    return "ready"


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(flags, key=lambda item: (-SEVERITY_RANK.get(item.severity, 0), item.shot, item.kind))
