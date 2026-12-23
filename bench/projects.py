"""Choose real projects at random and fetch only the files the benchmark needs.

The order was drawn and committed before the linker existed. Development projects shape the design.
Held-out projects are opened only after the linker is finished, and are scored once.

    uv run python -m bench.projects draw       fix the random order (done once)
    uv run python -m bench.projects fetch dev  download the development projects
"""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
CANDIDATES = HERE / "real" / "candidates.json"
ORDER = HERE / "real" / "order.json"
CACHE = HERE / ".cache" / "projects"
SEED = 20261223
DEV_COUNT = 5
KEEP = (
    "*.tex",
    "*.ltx",
    "*.csv",
    "*.tsv",
    "*.json",
    "*.jsonl",
    "*.md",
    "*.py",
    "*.yaml",
    "*.yml",
    "LICENSE*",
)


def draw_order(projects: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Shuffle eligible projects, one per owner, alternating between starred and other projects."""
    eligible = [
        p for p in projects
        if p["qualifies"] and 30 <= p["testable_numbers"] <= 800
        and p["result_files"] >= 2 and p["tables"] >= 2
    ]  # fmt: skip
    random.Random(SEED).shuffle(eligible)
    owners: set[str] = set()
    starred: list[str] = []
    other: list[str] = []
    for p in eligible:
        owner = p["project"].split("/")[0].lower()
        if owner not in owners:
            owners.add(owner)
            (starred if p["stars"] >= 3 else other).append(f"{p['project']}@{p['commit']}")
    order: list[str] = []
    while starred or other:
        order += [queue.pop(0) for queue in (starred, other) if queue]
    return {"dev": order[:DEV_COUNT], "held_out": order[DEV_COUNT:]}


def folder(project: str) -> Path:
    name = project.partition("@")[0]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name) or ".." in name:
        raise ValueError(f"not a GitHub project name: {name}")
    return CACHE / name.replace("/", "__")


def fetch(project: str) -> Path:
    """Check out one pinned commit, only the text files we read. Nothing from it is ever executed."""
    name, _, commit = project.partition("@")
    target = folder(project)
    if (target / ".fetched").exists():
        return target
    target.mkdir(parents=True, exist_ok=True)
    env = os.environ | {"GIT_LFS_SKIP_SMUDGE": "1", "GIT_TERMINAL_PROMPT": "0"}
    safe = ["-c", "core.symlinks=false", "-c", "core.longpaths=true", "-c", "core.hooksPath=/dev/null"]

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(target), *safe, *args], check=True, capture_output=True, env=env, timeout=300
        )

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", f"https://github.com/{name}.git", commit)
    git("sparse-checkout", "set", "--no-cone", *KEEP)
    git("checkout", "-q", "FETCH_HEAD")
    (target / ".fetched").write_text(commit, "utf-8")
    return target


def main(args: list[str]) -> None:
    if args == ["draw"]:
        projects = json.loads(CANDIDATES.read_text("utf-8"))["projects"]
        order = draw_order(projects)
        ORDER.write_text(json.dumps({"seed": SEED, **order}, indent=1), "utf-8")
        print(f"{len(order['dev'])} development, {len(order['held_out'])} held out (order fixed, not shown)")
    elif args[:1] == ["fetch"] and len(args) == 2:
        order = json.loads(ORDER.read_text("utf-8"))
        for project in order["dev"] if args[1] == "dev" else [args[1]]:
            print(fetch(project))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
