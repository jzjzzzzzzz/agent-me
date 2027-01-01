"""Learned temporal program geometry. Pure Python inference, no training data lookup.

Time operations project onto a sphere and signed strides onto a circle.
Only the fixed int8 projection is cached. No strings from the request survive.
"""

from __future__ import annotations

import json
import math
import re
import struct
import unicodedata
from base64 import b64decode
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

WEIGHTS = Path(__file__).with_name("temporal_metric.json")
# A one-step and a two-step move share a sign but have different phases.
PHASE = {
    i: (math.copysign(math.sqrt(0.75), i), 0.5 if abs(i) == 1 else -0.5) for i in (-2, -1, 1, 2)
}
OPS = ("entry", "weekday", "gap", "reject")
UNITS = ("d", "w", "m", "y", "reject")


@dataclass(frozen=True)
class Program:
    op: str
    step: int
    margin: float


def features(text: str) -> dict[str, float]:
    """Generic subwords, not an intent dictionary. Distinct features count once."""
    q = unicodedata.normalize("NFKC", text).casefold()
    tokens = re.findall(r"[a-z]+|\d+|[^\W_]", q)
    raw = {}
    for i, token in enumerate(tokens):
        raw["u" + token] = 1.0
        if i:
            raw["b" + tokens[i - 1] + " " + token] = 0.68
        if i > 1:
            raw["t" + " ".join(tokens[i - 2 : i + 1])] = 0.42
        if len(token) > 2:
            chars = "^" + token + "$"
            for j in range(len(chars) - 2):
                raw["c" + chars[j : j + 3]] = 0.39
    norm = math.sqrt(sum(w * w for w in raw.values()))
    return {k: v / norm for k, v in raw.items()}


@dataclass(frozen=True)
class Chart:
    joint: tuple[tuple[str, int], ...]
    scale: float
    weights: dict[str, tuple[int, ...]]


@lru_cache(maxsize=2)
def chart(calendar: bool) -> Chart:
    data = json.loads(WEIGHTS.read_text(encoding="utf-8"))["calendar" if calendar else "episodes"]
    joint = tuple((op, step) for op, step in data["joint"])
    width = len(joint) + len(UNITS if calendar else OPS) + 2
    decode = struct.Struct(f"{width}b").unpack
    return Chart(
        joint,
        data["scale"],
        {k: decode(b64decode(v, validate=True)) for k, v in data["rows"].items()},
    )


def nearest(values):
    norm = math.hypot(*values)
    if norm < 0.115:
        return None
    i, j = sorted(range(len(values)), key=values.__getitem__, reverse=True)[:2]
    margin = (values[i] - values[j]) / norm
    if values[i] < 0.25 or values[i] / norm < 0.60 or margin < 0.16:
        return None
    return i, margin


def predict(
    text: str, *, calendar: bool = False, flat: bool = False, observed: str | None = None
) -> Program | None:
    ops = UNITS if calendar else OPS
    space = chart(calendar)
    n = len(ops)
    out = [0.0] * (n + 2 + len(space.joint))
    for k, v in features(text).items():
        weights = space.weights.get(k)
        if weights:
            for i, w in enumerate(weights):
                out[i] += w * v * space.scale
    if flat:
        pick = nearest(out[n + 2 :])
        if not pick:
            return None
        op, step = space.joint[pick[0]]
        margin = pick[1]
    else:
        if observed and observed in ops:
            # Fixed observation on the action sphere: infer only the missing stride.
            op, margin = observed, 1.0
        else:
            pick = nearest(out[:n])
            if not pick:
                return None
            op = ops[pick[0]]
            margin = pick[1]
        sign, size = out[n : n + 2]
        radius = math.hypot(sign, size)
        step = 0
        if radius >= 0.13 and abs(sign) >= 0.16:
            # A small bias toward a single step when the magnitude is uncertain.
            size += 0.085
            radius = math.hypot(sign, size)
            # Reject projections between phases instead of rounding toward a neighbor.
            options = sorted(((sign * x + size * y) / radius, d) for d, (x, y) in PHASE.items())
            top, step = options[-1]
            separation = top - options[-2][0]
            if top < 0.79 or separation < 0.11 or abs(sign) < 0.10:
                return None
            margin = min(margin, separation)
    if observed and op != observed:
        return None
    if op == "reject" or (op == "gap" and not step) or (calendar and abs(step) != 1):
        return None
    return Program(op, step, round(margin, 4))


# Only lexical *shape* is parsed here. No operation/direction words.
STAMP = re.compile(r"(?<!\d)\d{4}-\d\d-\d\d(?!\d)")
INT = re.compile(r"\d+")


def operands(text: str) -> tuple[date, int, str] | None:
    text = unicodedata.normalize("NFKC", text)
    dates = STAMP.findall(text)
    masked = STAMP.sub(" @ ", text)
    counts = INT.findall(masked)
    if len(dates) != 1 or len(counts) != 1 or len(counts[0]) > 6:
        return None
    if re.search(r"[+\-−]\s*\d", masked):
        return None
    try:
        return date.fromisoformat(dates[0]), int(counts[0]), INT.sub(" # ", masked)
    except ValueError:
        return None


@dataclass(frozen=True)
class Calculation:
    start: date
    amount: int
    unit: str
    end: date
    margin: float


def calculate(text: str, *, flat: bool = False) -> Calculation | None:
    from .episode_dates import shift

    parsed = operands(text)
    if not parsed:
        return None
    start, count, q = parsed
    program = predict(q, calendar=True, flat=flat)
    if not program:
        return None
    amount = program.step * count
    try:
        return Calculation(
            start, amount, program.op, shift(start, amount, program.op), program.margin
        )
    except (ValueError, OverflowError):
        return None
