"""Take apart the names of files, folders and keys.

A name such as `vit_cifar10_seed3_20250101_1200` packs three settings and a timestamp into one string.
A name is split only when that reveals a grid, which is when the parts need fewer separate choices to
describe than the whole names do.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

Pairs = tuple[tuple[str, str], ...]  # (level, value) pairs, for example (("model", "vit"), ("seed", "3"))

# Words that number repetitions of one experiment, so that averaging over them makes sense.
REPEATS = frozenset(
    [
        "seed",
        "fold",
        "run",
        "trial",
        "rep",
        "repeat",
        "replicate",
        "iteration",
        "iter",
        "epoch",
        "step",
        "round",
        "index",
        "idx",
    ]
)

_DATE = r"20\d\d[-_.]?[01]\d[-_.]?[0-3]\d"
_TIME = r"[T_ -]?[0-2]\d[-_:.h]?[0-5]\d(?:[-_:.m]?[0-5]\d)?(?:\.\d+)?Z?"
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_HASH = r"(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}"
_ID = re.compile(
    rf"(?<![A-Za-z0-9.])(?:{_UUID}|{_DATE}(?:{_TIME})?|1[5-9]\d{{8}}(?:\d{{3}})?|{_HASH})(?![A-Za-z0-9])"
)
_REPEAT = re.compile(
    r"(?<![A-Za-z0-9])(seed|fold|run|trial|rep|repeat|replicate|iteration|iter|epoch|step|round)"
    r"[-_= ]?(\d+)(?![A-Za-z0-9]|\.\d)",
    re.IGNORECASE,
)
_SEPARATORS = ("|", "/", "__", "_", "--", "-", "+", ";", ",", ":", " ", ".")


def strip_ids(name: str) -> str:
    """Remove timestamps, hashes and other codes that say nothing about the experiment."""
    return _tidy(_ID.sub(" ", name)) if _ID.search(name) else name


def split_names(names: Iterable[str]) -> list[Pairs]:
    """Split each name into (level, value) pairs, the same way for all of them.

    Levels are "0", "1", ... for ordinary parts, and "seed", "fold" and so on for numbered repetitions.
    """
    rests: list[str] = []
    repeats: list[Pairs] = []
    for name in names:
        rest = strip_ids(name)
        found = tuple((match[1].lower(), match[2]) for match in _REPEAT.finditer(rest))
        rests.append(_tidy(_REPEAT.sub(" ", rest)) if found else rest)
        repeats.append(found)
    parts = _best_split(sorted(set(rests)))
    return [
        (*((str(i), part) for i, part in enumerate(parts[rest]) if part or not found), *found)
        for rest, found in zip(rests, repeats, strict=True)
    ]


def _best_split(names: Sequence[str]) -> dict[str, tuple[str, ...]]:
    """The split that needs the fewest separate choices.

    Six whole names are six choices. Split into two models and three datasets, they are one starting
    point, one other model and two other datasets: four choices. Fewer choices means a real grid.
    """
    best: dict[str, tuple[str, ...]] = {name: (name,) for name in names}
    fewest = len(names)
    for separator in _SEPARATORS:
        tokens = [name.split(separator) for name in names]
        count = min((len(t) for t in tokens), default=0)
        if count < 2:
            continue
        uneven = any(len(t) != count for t in tokens)
        for wide in range(count if uneven else 1):  # the part that may contain the separator itself
            after = count - 1 - wide
            parts = [
                (*t[:wide], separator.join(t[wide : len(t) - after]), *t[len(t) - after :]) for t in tokens
            ]
            choices = 1 + sum(len(set(column)) - 1 for column in zip(*parts, strict=True))
            if choices < fewest:
                best, fewest = dict(zip(names, parts, strict=True)), choices
    return best


def _tidy(name: str) -> str:
    """Close the gaps that removing a part leaves between separators."""
    return re.sub(r"[-_ ]* [-_ ]*", "_", name).strip("-_ ")
