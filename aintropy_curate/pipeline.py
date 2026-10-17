"""The curation chain, in the shape of the Kuration pipeline.

The wheel is not on this machine. `explain` is the call that would be made,
and the gaps are the operators that call cannot run here. The measurements
themselves live in `measure`.
"""

from __future__ import annotations

from aintropy_curate.taxonomy import (
    COLLISION_TARGET,
    N_BINS,
    REFERENCE_SOURCE,
    STRIDE,
    WINDOW,
)

STEPS = (
    "input(fields.action = W,A,S,D, time = frame)",
    f"window({WINDOW}, stride={STRIDE})",
    "state_shift(controls = W,A,S,D)",
    "score(aintropy/action-state-consistency)",
    "blocked from the unobstructed-movement curve",
    "filter(null_fraction < 0.5)",
    f"pool(reference = {REFERENCE_SOURCE})",
    f"bin(w_shift_mean, bins={N_BINS})",
    f"sample(equal) and oversample(blocked, target={COLLISION_TARGET})",
    "split(recording)",
    "output(manifest sha256)",
)

GAPS = (
    "kuration does not import. The Drive file linked from arXiv:2610.09305 "
    "returns a Google sign-in page, and the docs page still says private preview.",
    "pixel_shift joins a video and measures optical flow. These logs already "
    "contain pose, and the published chain has no state_shift for that column.",
    "score() compares a press with a baseline the caller supplies. It does not "
    "ask whether the action column was computed from the velocity it then scores.",
    "collision is described as classifying wall hits. The curve test is the "
    "signal that classifier is fed. This run has the signal and not the class.",
    "slam_reconstruct needs frames. The position column is already the trajectory, "
    "so coverage was not the axis this corpus was missing.",
)


def sdk_status() -> dict[str, object]:
    try:
        import kuration  # type: ignore
    except ImportError as exc:
        return {"importable": False, "error": str(exc)}
    return {
        "importable": True,
        "file": getattr(kuration, "__file__", ""),
        "version": getattr(kuration, "__version__", ""),
    }


def explain() -> dict[str, object]:
    return {"steps": list(STEPS), "gaps": list(GAPS), "sdk": sdk_status()}
