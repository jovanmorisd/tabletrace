"""Print the shape of result files, to write labels by hand.

uv run python -m bench.peek <file or folder> [--deep N] [--wide N]
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def shape(node: Any, deep: int, wide: int, indent: int = 0, key: str = "") -> None:
    pad = "  " * indent
    if isinstance(node, dict | list):
        items = list(node.items()) if isinstance(node, dict) else [(f"[{i}]", v) for i, v in enumerate(node)]
        flat = all(not isinstance(v, dict | list) for _, v in items)
        if flat:
            print(f"{pad}{key} " + ", ".join(f"{k}={str(v)[:38]}" for k, v in items[: wide * 3])[:260])
            return
        print(f"{pad}{key} ({len(items)})")
        for i, (name, value) in enumerate(items):
            if i >= wide or indent >= deep:
                print(f"{pad}  … " + ", ".join(k for k, _ in items[i:])[:200])
                break
            shape(value, deep, wide, indent + 1, name)
    else:
        print(f"{pad}{key} = {str(node)[:90]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="+")
    parser.add_argument("--deep", type=int, default=5)
    parser.add_argument("--wide", type=int, default=6)
    args = parser.parse_args()
    for path in args.path:
        print(f"## {path.name}")
        if path.suffix == ".json":
            shape(json.loads(path.read_text("utf-8")), args.deep, args.wide)
        else:
            with path.open(encoding="utf-8", newline="") as file:
                rows = (
                    file.readlines() if path.suffix == ".jsonl" else [",".join(r) for r in csv.reader(file)]
                )
            print(f"{len(rows)} rows\n" + "\n".join(r.rstrip()[:260] for r in rows[: args.wide]))


if __name__ == "__main__":
    main()
