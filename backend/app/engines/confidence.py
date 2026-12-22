"""Confidence engine: how likely a student is to reach their goal in one class.

Implements `docs/confidence-spec.md`. Plain deterministic code: no model, no network, no database.
Every weight, threshold, exponent, window and clamp is read from `confidence_config.json`, whose
`version` is stored on every snapshot, so an old score can be reproduced.

    conf = 0.90*G + 0.02*T + 0.03*F + 0.02*E + 0.02*K + 0.01*V
    G    = 0.65*L + 0.15*R + 0.15*A + 0.05*Z

Each signal is its own function: plain data in, a value in [0, 1] or `None` (no data) out. A signal
with no data is dropped and the remaining weights are renormalised (spec R11); the one exception is
Z, whose weight folds into L. Only the *inputs* of F (instructor feedback) ever come from a model
(`app/ai/feedback.py`); the arithmetic never does.

The public function takes numbers only. It has no parameter for a name, email, gender or any
demographic field: passing one raises `TypeError` (fairness rule).
"""

from __future__ import annotations

import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Labels (the thresholds are in the config; these are only the words)
# ---------------------------------------------------------------------------

STRONG = "Strong"
ON_TRACK = "On track"
NEEDS_ATTENTION = "Needs attention"
LABELS = (NEEDS_ATTENTION, ON_TRACK, STRONG)  # weakest first

GOAL_LETTERS = ("A", "AB", "B", "BC", "C")

SIGNALS = ("L", "R", "A", "Z", "T", "F", "E", "K", "V")
TOP_LEVEL = ("G", "T", "F", "E", "K", "V")
GRADE_BLOCK = ("L", "R", "A", "Z")

# Source keys for Why rows; the class page maps them to names on screen.
SRC_GRADEBOOK = "gradebook"
SRC_TREND = "trend"
SRC_CLASS_STATS = "class_stats"
SRC_FEEDBACK = "feedback"
SRC_HABITS = "habits"
SRC_RULE = "rule"
SRC_LATEST = "latest_item"  # no longer produced; kept so older snapshots still render

CONFIG_PATH = Path(__file__).with_name("confidence_config.json")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


class ConfigError(ValueError):
    """The config file is missing, malformed or breaks a rule (weights must sum to 1)."""


@dataclass(frozen=True)
class ConfidenceConfig:
    version: str
    weights: Mapping[str, float]
    g_weights: Mapping[str, float]
    k: float
    default_target_pct: float
    trend_min_items: int
    trend_max_items: int
    slope_clip: float
    iqr_to_sigma: float
    z_range: float
    early_window_hours: float
    consistency_min_items: int
    score_stdev_scale: float
    timing_stdev_scale_hours: float
    stress_window_days: int
    recency_step: float
    feedback_samples: int
    needs_attention_below: float
    strong_above: float
    full_trust_graded_weight: float
    shrink_default: float
    student_share: float
    gap_min: float
    gap_max_level: int
    card_drop: float
    lead_multiplier: float
    base_days: Mapping[str, float]
    hours_coefficient: float
    hours_reference: float
    collision_days: int
    sprint_days: int
    raw: Mapping[str, Any] = field(repr=False, default_factory=dict)


def _num(d: Mapping[str, Any], *path: str) -> float:
    cur: Any = d
    for key in path:
        if not isinstance(cur, Mapping) or key not in cur:
            raise ConfigError(f"config is missing {'.'.join(path)}")
        cur = cur[key]
    if isinstance(cur, bool) or not isinstance(cur, (int, float)) or not math.isfinite(cur):
        raise ConfigError(f"config {'.'.join(path)} must be a finite number")
    return float(cur)


def parse_config(d: Mapping[str, Any]) -> ConfidenceConfig:
    """Validate a config mapping. Raises `ConfigError`."""
    version = d.get("version")
    if not isinstance(version, str) or not version:
        raise ConfigError("config needs a version string")
    weights = {k: _num(d, "weights", k) for k in TOP_LEVEL}
    g_weights = {k: _num(d, "grades_block", k) for k in GRADE_BLOCK}
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ConfigError("the six top-level weights must sum to 1")
    if abs(sum(g_weights.values()) - 1.0) > 1e-9:
        raise ConfigError("the four grades-block weights must sum to 1")
    if min(*weights.values(), *g_weights.values()) < 0:
        raise ConfigError("weights must not be negative")
    base_days_raw = d.get("lead", {}).get("base_days") if isinstance(d.get("lead"), dict) else None
    if not isinstance(base_days_raw, dict) or "other" not in base_days_raw:
        raise ConfigError("config lead.base_days needs a base for every kind, including 'other'")
    base_days = {str(k): float(v) for k, v in base_days_raw.items()}
    cfg = ConfidenceConfig(
        version=version,
        weights=weights,
        g_weights=g_weights,
        k=_num(d, "level", "k"),
        default_target_pct=_num(d, "level", "default_target_pct"),
        trend_min_items=int(_num(d, "trend", "min_items")),
        trend_max_items=int(_num(d, "trend", "max_items")),
        slope_clip=_num(d, "trend", "slope_clip_points_per_week"),
        iqr_to_sigma=_num(d, "standing", "iqr_to_sigma"),
        z_range=_num(d, "standing", "z_range"),
        early_window_hours=_num(d, "early", "window_hours"),
        consistency_min_items=int(_num(d, "consistency", "min_items")),
        score_stdev_scale=_num(d, "consistency", "score_stdev_scale_points"),
        timing_stdev_scale_hours=_num(d, "consistency", "timing_stdev_scale_hours"),
        stress_window_days=int(_num(d, "stress", "window_days")),
        recency_step=_num(d, "feedback", "recency_weight_step"),
        feedback_samples=int(_num(d, "feedback", "samples")),
        needs_attention_below=_num(d, "labels", "needs_attention_below"),
        strong_above=_num(d, "labels", "strong_above"),
        full_trust_graded_weight=_num(d, "shrinkage", "graded_weight_for_full_trust"),
        shrink_default=_num(d, "shrinkage", "default_target"),
        student_share=_num(d, "planning", "student_share"),
        gap_min=_num(d, "critical_gap", "min_gap"),
        gap_max_level=int(_num(d, "critical_gap", "max_level")),
        card_drop=_num(d, "decision_card", "drop_that_makes_a_card"),
        lead_multiplier=_num(d, "lead", "multiplier"),
        base_days=base_days,
        hours_coefficient=_num(d, "hours", "coefficient"),
        hours_reference=_num(d, "hours", "reference_confidence"),
        collision_days=int(_num(d, "collision", "within_days")),
        sprint_days=int(_num(d, "collision", "sprint_days")),
        raw=dict(d),
    )
    if not 0 < cfg.default_target_pct <= 100:
        raise ConfigError("level.default_target_pct must be in (0, 100]")
    if not 0 <= cfg.needs_attention_below <= cfg.strong_above <= 1:
        raise ConfigError(
            "label thresholds must satisfy 0 <= needs_attention_below <= strong_above <= 1"
        )
    if cfg.trend_min_items < 2 or cfg.trend_max_items < cfg.trend_min_items:
        raise ConfigError("trend item counts are not valid")
    if cfg.feedback_samples < 1:
        raise ConfigError("feedback.samples must be at least 1")
    if not 0 < cfg.student_share <= 1:
        raise ConfigError("planning.student_share must be in (0, 1]")
    if not 0 < cfg.hours_reference <= 1 or cfg.full_trust_graded_weight <= 0:
        raise ConfigError("hours.reference_confidence and shrinkage weight must be positive")
    return cfg


def load_config(path: Path | str | None = None) -> ConfidenceConfig:
    """Read and validate a config file (default: the one next to this module)."""
    p = Path(path) if path is not None else CONFIG_PATH
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(
            f"cannot read the confidence config {p.name}: {type(exc).__name__}"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError("the confidence config must be a JSON object")
    return parse_config(data)


CONFIG = load_config()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _finite(x: object, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise TypeError(f"{name} must be a number, got {type(x).__name__}")
    if not math.isfinite(x):
        raise ValueError(f"{name} must be finite")
    return float(x)


def round3(x: float) -> float:
    """Round half up to 3 places (the labels and the test vectors are stated to 3 places)."""
    return float(Decimal(repr(float(x))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


def fmt_num(x: float) -> str:
    text = f"{x:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def label_for(value: float | Decimal, cfg: ConfidenceConfig | None = None) -> str:
    """`< needs_attention_below` Needs attention; `> strong_above` Strong; otherwise On track.

    Both edges belong to On track (0.70 and 0.85), as in spec section 4. Compared as decimals, so
    0.85 is never pushed over the line by binary float error.
    """
    c = cfg or CONFIG
    if not isinstance(value, Decimal):
        value = _finite(value, "value")
    v = value if isinstance(value, Decimal) else Decimal(repr(value))
    if v < Decimal(repr(c.needs_attention_below)):
        return NEEDS_ATTENTION
    if v > Decimal(repr(c.strong_above)):
        return STRONG
    return ON_TRACK


def blend(runway: float, student: float, cfg: ConfidenceConfig | None = None) -> float:
    """Planning confidence: the average of the student's value and Runway's (spec R19)."""
    c = cfg or CONFIG
    r, s = _finite(runway, "runway"), _finite(student, "student")
    if not (0.0 <= r <= 1.0 and 0.0 <= s <= 1.0):
        raise ValueError("confidence values must be between 0 and 1")
    share = Decimal(repr(c.student_share))
    mixed = Decimal(repr(r)) * (Decimal(1) - share) + Decimal(repr(s)) * share
    return float(mixed.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------------------
# Signals. Each takes plain data and returns a value in [0, 1] or None (no data).
# ---------------------------------------------------------------------------


def level(
    grade_pct: float | None, target_pct: float, cfg: ConfidenceConfig | None = None
) -> float | None:
    """L = min(1, grade / target) ^ k. A big shortfall costs more than a small one."""
    c = cfg or CONFIG
    if grade_pct is None:
        return None
    g = _finite(grade_pct, "grade_pct")
    t = _finite(target_pct, "target_pct")
    if t <= 0:
        raise ValueError("target_pct must be positive")
    return clip(g / t) ** c.k


@dataclass(frozen=True)
class GradedPoint:
    """One graded item for the trend: when it was graded and its score in percent."""

    when: datetime
    pct: float


def trend(
    points: Sequence[GradedPoint], cfg: ConfidenceConfig | None = None
) -> tuple[float | None, float | None]:
    """R: least-squares slope of the last 3 to 5 scores, in points per week, mapped to [0, 1].

    Returns (R, slope). Flat is 0.5; 10 points a week up or more is 1.0; down 10 or more is 0.0.
    No data with fewer than 3 items, or when every item has the same date (no slope exists).
    """
    c = cfg or CONFIG
    ordered = sorted(points, key=lambda p: p.when)[-c.trend_max_items :]
    if len(ordered) < c.trend_min_items:
        return None, None
    t0 = ordered[0].when
    xs = [(p.when - t0).total_seconds() / (7 * 86400.0) for p in ordered]
    ys = [_finite(p.pct, "pct") for p in ordered]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-12:
        return None, None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
    clipped = clip(slope, -c.slope_clip, c.slope_clip)
    return (clipped + c.slope_clip) / (2 * c.slope_clip), slope


def same_type(pcts: Sequence[float], target_pct: float) -> float | None:
    """A: mean score of the items of one type, relative to the target, clipped to [0, 1].

    The stored class-level confidence passes every graded item (all types averaged); the planner
    may pass only the type of the assessment it is planning (spec section 3, A).
    """
    if not pcts:
        return None
    t = _finite(target_pct, "target_pct")
    if t <= 0:
        raise ValueError("target_pct must be positive")
    return clip(sum(_finite(p, "pct") for p in pcts) / len(pcts) / t)


@dataclass(frozen=True)
class StandingItem:
    """One graded item with what Canvas says about the class, all in percent of the item."""

    score_pct: float
    mean_pct: float | None = None
    sd_pct: float | None = None
    q1_pct: float | None = None
    q3_pct: float | None = None


def class_standing(
    items: Sequence[StandingItem], cfg: ConfidenceConfig | None = None
) -> tuple[float | None, float | None]:
    """Z: z-score against the class on each item, averaged, mapped to [0, 1]. Returns (Z, mean z).

    sigma is the class standard deviation, or (Q3 - Q1) / 1.349 when only quartiles exist. An item
    with no mean or no sigma is skipped, and a standard deviation is never invented: with only a
    class mean (all Canvas gives us today) there is no Z, and its weight folds into L.
    """
    c = cfg or CONFIG
    zs: list[float] = []
    for it in items:
        if it.mean_pct is None:
            continue
        if it.sd_pct is not None:
            sigma = it.sd_pct
        elif it.q1_pct is not None and it.q3_pct is not None:
            sigma = (it.q3_pct - it.q1_pct) / c.iqr_to_sigma
        else:
            continue
        if not math.isfinite(sigma) or sigma <= 0:
            continue
        zs.append((_finite(it.score_pct, "score_pct") - _finite(it.mean_pct, "mean_pct")) / sigma)
    if not zs:
        return None, None
    mean_z = sum(zs) / len(zs)
    return clip((mean_z + c.z_range) / (2 * c.z_range)), mean_z


def on_time(flags: Sequence[bool]) -> float | None:
    """T: on-time submissions over submissions due so far. Missing counts as not on time."""
    if not flags:
        return None
    return sum(1 for f in flags if f) / len(flags)


def early_start(
    hours_before_due: Sequence[float], cfg: ConfidenceConfig | None = None
) -> float | None:
    """E: mean of clip(hours before due / window, 0, 1). A late submission counts 0."""
    c = cfg or CONFIG
    if not hours_before_due:
        return None
    return sum(clip(_finite(h, "hours") / c.early_window_hours) for h in hours_before_due) / len(
        hours_before_due
    )


def consistency(
    score_pcts: Sequence[float],
    hours_before_due: Sequence[float],
    cfg: ConfidenceConfig | None = None,
) -> float | None:
    """K: 1 - clip(stdev(scores) / 25), averaged with the same for submission timing.

    Needs at least 4 graded items. Timing joins only when there are at least 2 submissions.
    """
    c = cfg or CONFIG
    if len(score_pcts) < c.consistency_min_items:
        return None
    terms = [1.0 - clip(statistics.stdev(score_pcts) / c.score_stdev_scale)]
    if len(hours_before_due) >= 2:
        terms.append(1.0 - clip(statistics.stdev(hours_before_due) / c.timing_stdev_scale_hours))
    return sum(terms) / len(terms)


def stress(tags: Sequence[float]) -> float | None:
    """V: 1 - mean stress over the recent window (each tag in [0, 1]).

    Always None until Study Buddy exists to produce the tags.
    """
    if not tags:
        return None
    return clip(1.0 - sum(clip(_finite(t, "stress")) for t in tags) / len(tags))


@dataclass(frozen=True)
class FeedbackScore:
    """One instructor comment, scored upstream by the model (`app/ai/feedback.py`)."""

    strength: float
    quote: str = ""
    themes: tuple[str, ...] = ()
    comment_id: str = ""


def feedback_strength(
    scores: Sequence[FeedbackScore], cfg: ConfidenceConfig | None = None
) -> float | None:
    """F: weighted mean of the strength scores, newer comments slightly heavier.

    `scores` are in order, oldest first; the i-th gets weight 1 + step * i.
    """
    c = cfg or CONFIG
    if not scores:
        return None
    weights = [1.0 + c.recency_step * i for i in range(len(scores))]
    total = sum(
        w * clip(_finite(s.strength, "strength")) for w, s in zip(weights, scores, strict=True)
    )
    return total / sum(weights)


# ---------------------------------------------------------------------------
# Combining
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Combined:
    value: float | None  # None when there is no grade (the grades block needs L)
    g: float | None
    weights_used: Mapping[str, float]  # effective weight of each signal, summing to 1
    dropped: tuple[str, ...]
    z_folded: bool


def combine(signals: Mapping[str, float | None], cfg: ConfidenceConfig | None = None) -> Combined:
    """The formula of spec section 2, with missing signals dropped and weights renormalised."""
    c = cfg or CONFIG
    for name, v in signals.items():
        if name not in SIGNALS:
            raise ValueError(f"unknown signal {name!r}")
        if v is not None and not (0.0 <= v <= 1.0):
            raise ValueError(f"signal {name} must be in [0, 1], got {v}")
    sig = {name: signals.get(name) for name in SIGNALS}
    dropped = [name for name in SIGNALS if sig[name] is None]

    # The grades block. It needs L; Z with no data folds its weight into L.
    gw = dict(c.g_weights)
    z_folded = sig["Z"] is None and sig["L"] is not None
    if z_folded:
        gw["L"] += gw.pop("Z")
    block = {k: gw[k] for k in gw if sig[k] is not None}
    if sig["L"] is None or not block:
        return Combined(None, None, {}, tuple(dropped), z_folded)
    gsum = sum(block.values())
    g_eff = {k: w / gsum for k, w in block.items()}
    g = sum(g_eff[k] * sig[k] for k in g_eff)  # type: ignore[operator]

    parts: dict[str, float] = {"G": g}
    for k in ("T", "F", "E", "K", "V"):
        if sig[k] is not None:
            parts[k] = sig[k]  # type: ignore[assignment]
    used = {k: c.weights[k] for k in parts}
    s = sum(used.values())
    top_eff = {k: w / s for k, w in used.items()}
    value = clip(sum(top_eff[k] * parts[k] for k in parts))

    eff: dict[str, float] = {k: top_eff[k] for k in top_eff if k != "G"}
    for k, w in g_eff.items():
        eff[k] = top_eff["G"] * w
    return Combined(value, g, eff, tuple(dropped), z_folded)


def shrink(
    conf: float | None,
    graded_weight: float,
    other_confs: Sequence[float],
    cfg: ConfidenceConfig | None = None,
) -> tuple[float, float, float]:
    """Early-term shrinkage (spec R12). Returns (final, lambda, target).

    lambda = min(1, graded_weight / 0.25). The target is the mean of the other classes' scores, or
    0.75 when there are none. With no score at all (nothing graded) the target is the answer.
    """
    c = cfg or CONFIG
    gw = clip(_finite(graded_weight, "graded_weight"))
    lam = min(1.0, gw / c.full_trust_graded_weight)
    target = sum(other_confs) / len(other_confs) if other_confs else c.shrink_default
    if conf is None:
        return target, 0.0, target
    return lam * conf + (1.0 - lam) * target, lam, target


def lead_days(
    base: float, planning_confidence: float, cfg: ConfidenceConfig | None = None
) -> float:
    """base * (1 + 3 * (1 - planning confidence)): a lower score starts prep earlier (spec R23)."""
    c = cfg or CONFIG
    return base * (
        1.0 + c.lead_multiplier * (1.0 - clip(_finite(planning_confidence, "planning_confidence")))
    )


def base_lead_days(kind: str, cfg: ConfidenceConfig | None = None) -> float:
    c = cfg or CONFIG
    return c.base_days.get(kind, c.base_days["other"])


def hours_multiplier(planning_confidence: float, cfg: ConfidenceConfig | None = None) -> float:
    """Study-time scale (spec R24), the same shape as the lead time, equal to 1.0 at the reference.

    (1 + 3 * (1 - c)) / (1 + 3 * (1 - reference)): the default minutes of each kind apply at the
    reference confidence; a weaker class gets more, a stronger class less.
    """
    c = cfg or CONFIG
    conf = clip(_finite(planning_confidence, "planning_confidence"))
    return (1.0 + c.hours_coefficient * (1.0 - conf)) / (
        1.0 + c.hours_coefficient * (1.0 - c.hours_reference)
    )


def confidence_for_label(
    current: float | None, label: str, cfg: ConfidenceConfig | None = None
) -> float:
    """The planning confidence to use for "what if this class were `label`".

    The current value when it already has that label; otherwise the nearest edge of the label's
    band, the smallest change that makes the label true (Needs attention just under 0.70, On track
    at 0.70 or at 0.85, Strong just over 0.85). Used by the week-at-a-glance preview only.
    """
    c = cfg or CONFIG
    base = c.shrink_default if current is None else _finite(current, "current")
    if label not in LABELS:
        raise ValueError(f"unknown confidence label {label!r}")
    if label_for(base, c) == label:
        return base
    if label == STRONG:
        return c.strong_above + 0.001
    if label == NEEDS_ATTENTION:
        return c.needs_attention_below - 0.001
    return c.needs_attention_below if base < c.needs_attention_below else c.strong_above


def critical_gap_level(
    student: float | None,
    runway: float,
    previous_gap: float | None,
    earlier_suggestions: int,
    cfg: ConfidenceConfig | None = None,
) -> int:
    """0 for no suggestion, else 1 to 3 (gentle note, notification, class-page card). Spec R20.

    A suggestion needs the student's value to exceed Runway's by at least 0.15 *and* the gap to have
    widened since the last new-grade event. The caller calls this once per new-grade event.
    """
    c = cfg or CONFIG
    if student is None:
        return 0
    gap = _finite(student, "student") - _finite(runway, "runway")
    if gap < c.gap_min - 1e-12:
        return 0
    if previous_gap is not None and gap <= previous_gap + 1e-12:
        return 0
    return min(c.gap_max_level, earlier_suggestions + 1)


def should_make_card(
    old_label: str | None,
    new_label: str,
    old_value: float | None,
    new_value: float,
    cfg: ConfidenceConfig | None = None,
) -> bool:
    """A label change, or a drop of 0.10 or more, makes a decision card (spec R29)."""
    c = cfg or CONFIG
    if old_label is None or old_value is None:
        return False
    return old_label != new_label or (old_value - new_value) >= c.card_drop - 1e-12


# ---------------------------------------------------------------------------
# The whole computation for one class
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConfidenceInputs:
    """Numbers only. There is deliberately no field for a name, email or any demographic."""

    grade_pct: float | None = None
    target_pct: float | None = None  # None: the default target is used and the Why panel says so
    graded_count: int = 0
    graded_weight: float = 0.0  # fraction of the final grade already graded, 0 to 1
    points: tuple[GradedPoint, ...] = ()
    score_pcts: tuple[float, ...] = ()  # every graded, counted item (class-level A and K)
    standing: tuple[StandingItem, ...] = ()
    on_time: tuple[bool, ...] = ()
    hours_before_due: tuple[float, ...] = ()
    feedback: tuple[FeedbackScore, ...] = ()
    stress: tuple[float, ...] = ()


ALLOWED_INPUTS: tuple[str, ...] = tuple(f.name for f in fields(ConfidenceInputs))


@dataclass(frozen=True)
class WhyRow:
    dir: str  # "up" | "down" | "flat"
    text: str  # a template filled with the numbers used in the calculation
    source: str  # one of the SRC_* keys
    delta: float  # weight x (signal - 0.5), the contribution used to rank the rows


@dataclass(frozen=True)
class ConfidenceResult:
    value: float  # Runway's value (`ai_confidence`), after shrinkage, 3 decimals
    label: str  # label of `value`
    previous: float | None
    reason: str | None
    student: float | None
    blend: float | None  # planning value when the student set one
    effective: float  # `planning_confidence`: the blend when present, else `value`
    effective_label: str
    why: tuple[WhyRow, ...]
    rules_applied: tuple[str, ...]  # "target_default", "shrinkage", "no_grades", "z_folded"
    raw: float | None = None  # before shrinkage; None when nothing is graded
    signals: Mapping[str, float | None] = field(default_factory=dict)
    weights_used: Mapping[str, float] = field(default_factory=dict)
    dropped: tuple[str, ...] = ()
    shrink_lambda: float = 1.0
    shrink_target: float | None = None
    graded_weight: float = 0.0
    target_pct: float = 90.0
    target_defaulted: bool = False
    config_version: str = ""
    evidence: tuple[Mapping[str, Any], ...] = ()


_NAMES = {
    "L": "Grade against your target",
    "R": "Trend in recent scores",
    "A": "Average score",
    "Z": "Standing in the class",
    "T": "On-time submissions",
    "F": "Instructor feedback",
    "E": "Starting early",
    "K": "Consistency",
    "V": "Stress",
}
_SOURCE = {
    "L": SRC_GRADEBOOK,
    "A": SRC_GRADEBOOK,
    "R": SRC_TREND,
    "Z": SRC_CLASS_STATS,
    "T": SRC_HABITS,
    "E": SRC_HABITS,
    "K": SRC_HABITS,
    "F": SRC_FEEDBACK,
    "V": SRC_HABITS,
}


def _dir(x: float) -> str:
    return "up" if x > 0.002 else "down" if x < -0.002 else "flat"


def _signal_text(
    name: str, inputs: ConfidenceInputs, target: float, facts: Mapping[str, Any]
) -> str:
    if name == "L":
        g = inputs.grade_pct or 0.0
        gap = g - target
        word = (
            f"{fmt_num(abs(gap))} points {'under' if gap < 0 else 'above'}" if gap else "right at"
        )
        return f"Grade is {fmt_num(g)}%, {word} your target of {fmt_num(target)}%"
    if name == "R":
        slope = facts["slope"]
        if abs(slope) < 0.05:
            return "Your recent scores are flat"
        way = "rising" if slope > 0 else "falling"
        return f"Your recent scores are {way} about {fmt_num(abs(slope))} points a week"
    if name == "A":
        items = _plural(inputs.graded_count, "graded item")
        return f"Your average score is {fmt_num(facts['mean_pct'])}% across {items}"
    if name == "Z":
        z = facts["mean_z"]
        side = "above" if z >= 0 else "below"
        return f"You are {fmt_num(abs(z))} standard deviations {side} the class on graded work"
    if name == "T":
        n = len(inputs.on_time)
        k = sum(1 for f in inputs.on_time if f)
        return f"On time for {k} of {n} submissions due so far"
    if name == "E":
        mean_h = facts["mean_hours"]
        when = "early" if mean_h >= 0 else "late"
        return f"You submit about {fmt_num(abs(mean_h))} hours {when} on average"
    if name == "K":
        return f"Your scores vary by about {fmt_num(facts['score_sd'])} points between items"
    if name == "F":
        n = len(inputs.feedback)
        reads = "strong" if facts["f"] >= 0.5 else "a place to improve"
        return f"Instructor feedback on {_plural(n, 'submission')} reads as {reads}"
    return _NAMES[name]


def compute_confidence(
    inputs: ConfidenceInputs,
    *,
    cfg: ConfidenceConfig | None = None,
    student_value: float | None = None,
    previous: float | None = None,
    other_confs: Sequence[float] = (),
    reason: str | None = None,
    evidence: Sequence[Mapping[str, Any]] = (),
) -> ConfidenceResult:
    """Confidence for one class. Deterministic: the same input gives the same output (spec R28).

    `other_confs` are the *raw* scores of the student's other classes (for early-term shrinkage).
    """
    c = cfg or CONFIG
    if not isinstance(inputs, ConfidenceInputs):
        raise TypeError("inputs must be a ConfidenceInputs")
    if (
        isinstance(inputs.graded_count, bool)
        or not isinstance(inputs.graded_count, int)
        or inputs.graded_count < 0
    ):
        raise ValueError("graded_count must be a non-negative int")
    if inputs.grade_pct is not None and not 0 <= _finite(inputs.grade_pct, "grade_pct") <= 150:
        raise ValueError("grade_pct must be between 0 and 150")
    if inputs.target_pct is not None and not 0 < _finite(inputs.target_pct, "target_pct") <= 100:
        raise ValueError("target_pct must be in (0, 100]")
    for v, name in ((student_value, "student_value"), (previous, "previous")):
        if v is not None and not 0.0 <= _finite(v, name) <= 1.0:
            raise ValueError(f"{name} must be between 0 and 1")
    if not 0.0 <= _finite(inputs.graded_weight, "graded_weight") <= 1.0:
        raise ValueError("graded_weight must be between 0 and 1")
    for conf in other_confs:
        if not 0.0 <= _finite(conf, "other confidence") <= 1.0:
            raise ValueError("other_confs must be between 0 and 1")

    defaulted = inputs.target_pct is None
    target = c.default_target_pct if defaulted else float(inputs.target_pct)  # type: ignore[arg-type]
    has_grade = inputs.grade_pct is not None and inputs.graded_count > 0

    facts: dict[str, Any] = {}
    sig: dict[str, float | None] = {k: None for k in SIGNALS}
    sig["L"] = level(inputs.grade_pct, target, c) if has_grade else None
    sig["R"], slope = trend(inputs.points, c)
    facts["slope"] = slope
    sig["A"] = same_type(inputs.score_pcts, target) if has_grade else None
    facts["mean_pct"] = (
        sum(inputs.score_pcts) / len(inputs.score_pcts) if inputs.score_pcts else None
    )
    sig["Z"], facts["mean_z"] = class_standing(inputs.standing, c)
    sig["T"] = on_time(inputs.on_time)
    sig["E"] = early_start(inputs.hours_before_due, c)
    facts["mean_hours"] = (
        sum(inputs.hours_before_due) / len(inputs.hours_before_due)
        if inputs.hours_before_due
        else None
    )
    sig["K"] = consistency(inputs.score_pcts, inputs.hours_before_due, c) if has_grade else None
    facts["score_sd"] = statistics.stdev(inputs.score_pcts) if len(inputs.score_pcts) >= 2 else None
    sig["V"] = stress(inputs.stress)
    sig["F"] = feedback_strength(inputs.feedback, c)
    facts["f"] = sig["F"]

    combined = combine(sig, c)
    raw = None if combined.value is None else round3(combined.value)
    final, lam, shrink_target = shrink(raw, inputs.graded_weight, other_confs, c)
    value = round3(final)
    label = label_for(value, c)

    student = None if student_value is None else round3(student_value)
    planning = None if student_value is None else blend(value, student_value, c)
    effective = value if planning is None else planning

    rules: list[str] = []
    if defaulted:
        rules.append("target_default")
    if raw is None:
        rules.append("no_grades")
    elif lam < 1.0:
        rules.append("shrinkage")
    if combined.z_folded:
        rules.append("z_folded")

    # The Why rows: the signals that moved the score most, then the notes about missing data.
    rows: list[WhyRow] = []
    ranked = sorted(
        combined.weights_used.items(), key=lambda kv: -abs(kv[1] * ((sig[kv[0]] or 0.0) - 0.5))
    )
    for name, weight in ranked[:5]:
        contribution = weight * ((sig[name] or 0.0) - 0.5)
        rows.append(
            WhyRow(
                _dir(contribution),
                _signal_text(name, inputs, target, facts),
                _SOURCE[name],
                float(contribution),
            )
        )
    if defaulted:
        rows.append(
            WhyRow(
                "flat",
                f"You have not set a target for this class, so Runway uses {fmt_num(target)}%",
                SRC_RULE,
                0.0,
            )
        )
    basis = "your other classes" if other_confs else "a typical class"
    if raw is None:
        rows.append(
            WhyRow(
                "flat",
                "Not enough data yet: nothing is graded, so Runway starts from "
                f"{shrink_target:.2f}, {basis}",
                SRC_RULE,
                0.0,
            )
        )
    else:
        missing = [n for n in ("R", "A", "Z", "T", "E", "K", "F", "V") if sig[n] is None]
        if missing:
            words = ", ".join(_NAMES[n].lower() for n in missing)
            note = f"Not enough data yet for: {words}. The rest is reweighted."
            if "Z" in missing:
                note += " Without class statistics, the class-standing weight goes to your grade."
            rows.append(WhyRow("flat", note, SRC_RULE, 0.0))
        if lam < 1.0:
            rows.append(
                WhyRow(
                    "flat",
                    f"Only {fmt_num(inputs.graded_weight * 100)}% of your grade is in, so this "
                    f"blends {fmt_num(lam * 100)}% of this class's own score with "
                    f"{shrink_target:.2f} from {basis}",
                    SRC_RULE,
                    0.0,
                )
            )

    return ConfidenceResult(
        value=value,
        label=label,
        previous=None if previous is None else round3(previous),
        reason=reason,
        student=student,
        blend=planning,
        effective=effective,
        effective_label=label_for(effective, c),
        why=tuple(rows),
        rules_applied=tuple(rules),
        raw=raw,
        signals=dict(sig),
        weights_used=dict(combined.weights_used),
        dropped=combined.dropped,
        shrink_lambda=lam,
        shrink_target=shrink_target,
        graded_weight=inputs.graded_weight,
        target_pct=target,
        target_defaulted=defaulted,
        config_version=c.version,
        evidence=tuple(dict(e) for e in evidence),
    )


RECORD_NUMBERS: tuple[str, ...] = ("student_value", "previous", "other_confs")


def confidence_from_record(
    record: Mapping[str, Any],
    *,
    cfg: ConfidenceConfig | None = None,
    reason: str | None = None,
    evidence: Sequence[Mapping[str, Any]] = (),
) -> ConfidenceResult:
    """Compute confidence from a wider record, using only the allowed numeric inputs.

    The inputs are `ALLOWED_INPUTS` (the fields of `ConfidenceInputs`) and the numbers in
    `RECORD_NUMBERS`. Any other key (name, email, gender, major, ...) is ignored, so it cannot
    change the result. This is the fairness boundary for callers holding a full student row.
    """
    picked = {k: record[k] for k in ALLOWED_INPUTS if k in record}
    return compute_confidence(
        ConfidenceInputs(**picked),
        cfg=cfg,
        student_value=record.get("student_value"),
        previous=record.get("previous"),
        other_confs=record.get("other_confs", ()),
        reason=reason,
        evidence=evidence,
    )
