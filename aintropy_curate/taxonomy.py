"""Thresholds for the control-contract gate.

The magnitude, decay, and symmetry cuts are the gaps reported between the
CS:GO and CS2 corpora in the Kuration paper. They were not fit on this
corpus. The deceleration cut is the one the Pearce labeler already uses
when it invents a counter-strafe.
"""

from __future__ import annotations

# Pearce records at the same 16 fps DIAMOND trains on.
FPS = 16.0

# Appendix B of the Kuration paper: 64-frame windows, stride 32.
WINDOW = 64
STRIDE = 32

# A frame counts as moving for the label-agreement check. Pearce treats
# speed under 0.1 as still and under 140 as walking, so 50 sits between.
MOVE_SPEED = 50.0

# Pearce's own inverse-dynamics rule: a speed drop steeper than 70 while
# the player was moving is labeled as the opposite key.
DECEL_DROP = 70.0
DECEL_PREV_SPEED = 100.0

# Holds of at least half a second are the contract. Shorter runs are taps.
HOLD_MIN = 8
TAP_MAX = 3

# A window is null when at least half its frames have no live player.
NULL_WINDOW = 0.5

# Blocked: the key is held, the player is alive, and forward speed stays
# under this fraction of the unobstructed hold speed for this many frames.
# 0.25 is a quarter of a run, which is below Pearce's walk threshold.
BLOCKED_FRAC = 0.25
BLOCKED_MIN_FRAMES = 4

# A window is free motion when W is held and the mean forward speed clears
# half the unobstructed speed.
FREE_FRAC = 0.5
W_MIN_FRAMES = 4

# Do not score a contract on fewer holds than this.
MIN_HOLDS = 30

# Paper: CS:GO peak shift was 1.4x to 2.1x CS2. A ratio past the low end
# is the mix that paper says the metrics did not catch.
POOL_MAGNITUDE = 1.4

# Paper: CS:GO backward/forward was 0.26, CS2 was 0.80. The two sides of
# that gap are the refuse rule.
SYMMETRY_LOW = 0.50
SYMMETRY_HIGH = 0.70

# Paper: CS:GO grew to 1.12-1.26 of in-hold speed after release. CS2 fell
# to 0.76-0.78. 1.05 and 0.85 sit between a hold that continues and one
# that decays, outside both reported bands' overlap.
DECAY_ACCEL = 1.05
DECAY_DECEL = 0.85

# Post-release window, in frames. Four frames is 0.25 s at 16 fps.
DECAY_TAIL = 4

# Large-shift keeps the top quartile of mean forward speed on W.
# Rare-trajectory keeps the bottom decile of speed. Both fixed, not tuned.
LARGE_SHIFT_QUANTILE = 0.75
RARE_QUANTILE = 0.10

# Quantile bins of W-shift. Eight matches the paper's pipeline example.
N_BINS = 8

# Collision-aware oversampling. Natural blocked mass is up-weighted until
# it is this share of the shard, and a window is repeated at most four times.
COLLISION_TARGET = 0.10
COLLISION_MAX_REPEAT = 4

# One recording in five is the test file. The split is the file number,
# so frames from one life cannot sit on both sides.
TEST_MOD = 5

# The reference contract is the clean Dust II capture. Scraped Dust II is
# the corpus DIAMOND trained on, and it does not log keys.
REFERENCE_SOURCE = "expert_dust2"

SEED = 42
N_BOOT = 1000

# Movement-key bits. The inferencer and the expert logger use the same names.
KEY_W = 1
KEY_A = 2
KEY_S = 4
KEY_D = 8

SOURCES = (
    "scraped_dust2",
    "expert_dust2",
    "aim_expert",
    "inferno_expert",
    "mirage_expert",
    "nuke_expert",
)

# Orient buckets, clockwise from forward, matching Pearce's eight-way split.
ORIENT_W = 0
ORIENT_WD = 1
ORIENT_D = 2
ORIENT_SD = 3
ORIENT_S = 4
ORIENT_AS = 5
ORIENT_A = 6
ORIENT_WA = 7
