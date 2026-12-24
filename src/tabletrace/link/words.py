"""How well a printed label and a stored name agree: "Rest." and rnnlg.rest, "med. ms" and median_ms.

Labels never create a link. They choose between candidates that the values cannot tell apart, and they
speak against a candidate when its name clearly belongs to another row.
"""

from __future__ import annotations

import re
from functools import lru_cache

_TOKEN = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+(?:\.\d+)?")
_FILLER = frozenset(["the", "of", "and", "in", "per", "a", "to", "by", "for", "on", "with", "n", "x"])
_SAME = {
    "f1": "f1", "avg": "mean", "average": "mean", "med": "median", "acc": "accuracy", "prec": "precision",
    "rec": "recall", "deviation": "std", "stdev": "std", "sd": "std", "params": "parameters", "mem": "memory",
    "tput": "throughput", "temp": "temperature", "maximum": "max", "minimum": "min", "total": "total",
}  # fmt: skip


@lru_cache(maxsize=100_000)
def tokens(text: str) -> frozenset[str]:
    found = {t.lower() for t in _TOKEN.findall(text.replace(",", ""))} - _FILLER
    return frozenset(_SAME.get(t, t) for t in found)


@lru_cache(maxsize=500_000)
def similarity(label: tuple[str, ...], name: tuple[str, ...]) -> float:
    """0 when nothing is shared, 1 when every word of the shorter side is found in the other."""
    left = frozenset().union(*(tokens(t) for t in label))
    right = frozenset().union(*(tokens(t) for t in name))
    if not left or not right:
        return 0.0
    small, large = sorted((left, right), key=len)
    return sum(max(_word(a, b) for b in large) for a in small) / len(small)


@lru_cache(maxsize=500_000)
def _word(a: str, b: str) -> float:
    if a == b:
        return 1.0
    short, long = sorted((a, b), key=len)
    if short.isdigit() or long.isdigit() or len(short) < 3:
        return 0.0
    return 0.8 if long.startswith(short) else 0.0
