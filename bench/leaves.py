"""Print what the results reader finds in a folder: `uv run python -m bench.leaves FOLDER [--grep TEXT]`."""

from __future__ import annotations

import argparse
import time
from collections import Counter
from pathlib import Path

from researchos.ingest.results import read_results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--grep", default="", help="only numbers whose file and pointer contain this")
    parser.add_argument("--rows", type=int, default=8)
    args = parser.parse_args()
    start = time.perf_counter()
    results = read_results(args.folder)
    seconds = time.perf_counter() - start
    files = Counter(x.file for x in results.leaves)
    print(f"{args.folder.name}: {len(results.leaves):,} numbers, {len(files)} files, {seconds:.1f}s")
    print("  most:", files.most_common(3), " skipped:", list(results.skipped.items())[:4])
    wanted = [x for x in results.leaves if args.grep in x.file + x.pointer]
    for x in wanted[:: max(1, len(wanted) // args.rows)][: args.rows]:
        print(f"  {x.value:<12g} {x.file}{x.pointer} {x.how}")
        print(f"     place    {x.place}\n     settings {x.settings}")


if __name__ == "__main__":
    main()
