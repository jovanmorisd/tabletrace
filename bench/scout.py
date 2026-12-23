"""Find public projects that hold both a LaTeX paper and the results behind it.

The rules are fixed here, before the linker exists, so the test projects are not picked because
the linker does well on them:

1. Public, not a fork, with a LaTeX table that has at least 8 testable numbers.
   A testable number has a decimal point and at least 3 significant digits.
2. CSV, TSV, JSON or JSONL result files in the same repository.
3. At least 30% of the testable numbers also appear among the stored values (or simple means of
   them), and at least 20 points more than shifted copies of the same numbers do. The shifted
   copies measure how often a match happens by accident.

Projects that pass are later shuffled with a fixed seed. Only a summary is written to disk.

Run from the engine folder:  python -I bench/scout.py bench/real/candidates.json
"""

from __future__ import annotations

import bisect
import csv
import io
import json
import math
import random
import re
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

QUERIES = [
    '"begin{tabular}" seeds filename:main.tex path:paper',
    '"begin{tabular}" toprule filename:main.tex path:paper',
    '"begin{tabular}" toprule filename:paper.tex',
    '"begin{tabular}" toprule filename:main.tex path:latex',
    '"begin{tabular}" toprule filename:main.tex path:manuscript',
    '"begin{tabular}" toprule filename:main.tex path:report',
    '"begin{tabular}" toprule accuracy path:tables extension:tex',
    '"begin{tabular}" toprule results path:paper extension:tex',
    '"begin{tabular}" toprule seeds path:docs extension:tex',
]
RESULT_EXT = (".csv", ".tsv", ".json", ".jsonl")
RESULT_HINT = re.compile(
    r"(result|output|log|run|metric|experiment|artifact|eval|table|summary|score|bench|ablation)", re.I
)
SKIP = re.compile(
    r"(^|/)(node_modules|\.vscode|\.github|\.venv|vendor)/|package(-lock)?\.json$|tsconfig|"
    r"(^|/)(vocab|tokenizer|merges|special_tokens)[^/]*\.json$",
    re.I,
)
TABULAR = re.compile(r"\\begin\{(tabular\*?|tabularx|tabulary|longtable)\}(.*?)\\end\{\1\}", re.S)
NUMBER = re.compile(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)?\.\d+(?![\w.])")
SEEDLIKE = re.compile(r"^(seed|run|fold|trial|rep|repeat|split_id|iteration)s?(_?id|_?idx|_?num)?$", re.I)
MAX_FILE, MAX_FILES, MAX_TOTAL = 400_000, 70, 5_000_000


def gh(args: list[str], stdin: str | None = None) -> str:
    done = subprocess.run(
        ["gh", "api", *args], input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=90
    )
    return done.stdout


def graphql(query: str) -> dict[str, Any]:
    try:
        return json.loads(gh(["graphql", "--input", "-"], json.dumps({"query": query}))).get("data") or {}
    except (json.JSONDecodeError, subprocess.TimeoutExpired):
        return {}


def search(query: str) -> set[str]:
    out = gh(
        [
            "-X",
            "GET",
            "search/code",
            "-f",
            f"q={query}",
            "-f",
            "per_page=100",
            "--jq",
            ".items[].repository.full_name",
        ]
    )
    return {line for line in out.splitlines() if re.fullmatch(r"[\w.-]+/[\w.-]+", line)}


def describe(names: list[str]) -> dict[str, dict[str, Any]]:
    parts = []
    for i, name in enumerate(names):
        owner, repo = name.split("/")
        parts.append(
            f'r{i}: repository(owner:"{owner}", name:"{repo}") {{ nameWithOwner isFork stargazerCount '
            f"licenseInfo {{ spdxId }} defaultBranchRef {{ target {{ oid }} }} }}"
        )
    data = graphql("{" + " ".join(parts) + "}")
    return {v["nameWithOwner"]: v for v in data.values() if v and v.get("defaultBranchRef")}


def list_files(name: str, commit: str) -> list[tuple[str, int]]:
    out = gh(
        [
            f"repos/{name}/git/trees/{commit}?recursive=1",
            "--jq",
            '.tree[] | select(.type=="blob") | "\\(.size)\\t\\(.path)"',
        ]
    )
    rows = (line.split("\t", 1) for line in out.splitlines() if "\t" in line)
    return [(path, int(size)) for size, path in rows if size.isdigit()]


def read_blobs(name: str, commit: str, paths: list[str]) -> dict[str, str]:
    owner, repo = name.split("/")
    texts: dict[str, str] = {}
    for start in range(0, len(paths), 25):
        chunk = paths[start : start + 25]
        body = " ".join(
            f"b{i}: object(expression: {json.dumps(f'{commit}:{p}')}) {{ ... on Blob {{ text }} }}"
            for i, p in enumerate(chunk)
        )
        data = graphql(f'{{ repository(owner:"{owner}", name:"{repo}") {{ {body} }} }}')
        found = data.get("repository") or {}
        for i, p in enumerate(chunk):
            blob = found.get(f"b{i}")
            if blob and blob.get("text"):
                texts[p] = blob["text"]
    return texts


def table_numbers(tex: str) -> list[list[tuple[float, float]]]:
    """For each table, its testable numbers as (value, unit in the last place)."""
    tex = re.sub(r"(?<!\\)%.*", "", tex)
    tables = []
    for match in TABULAR.finditer(tex):
        body = re.sub(
            r"\\(cite\w*|ref|label|multirow|cmidrule|vspace|hspace)\*?(\[[^\]]*\])?(\{[^{}]*\})?",
            " ",
            match.group(2),
        )
        numbers = []
        for text in NUMBER.findall(body):
            text = text.replace(",", "")
            decimals = len(text.split(".")[1])
            if len(text.replace(".", "").lstrip("+-0")) >= 3:
                numbers.append((float(text), 10.0**-decimals))
        tables.append(numbers)
    return tables


def number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(str(value).strip().rstrip("%"))
    except ValueError:
        return None
    return out if math.isfinite(out) else None


def walk(node: object, into: list[float]) -> None:
    if len(into) > 300_000:
        return
    if isinstance(node, dict):
        for value in node.values():
            walk(value, into)
    elif isinstance(node, list):
        numbers = [v for v in map(number, node) if v is not None]
        if 2 <= len(numbers) == len(node) <= 20:
            into.append(sum(numbers) / len(numbers))
        for value in node:
            walk(value, into)
    elif (value := number(node)) is not None:
        into.append(value)


def stored_values(path: str, text: str) -> list[float]:
    values: list[float] = []
    try:
        if path.lower().endswith(".json"):
            walk(json.loads(text), values)
        elif path.lower().endswith(".jsonl"):
            rows = [json.loads(line) for line in text.splitlines()[:5000] if line.strip()]
            walk(rows, values)
            values += seed_means([r for r in rows if isinstance(r, dict)])
        else:
            rows = list(csv.DictReader(io.StringIO(text), delimiter="\t" if path.endswith(".tsv") else ","))
            walk(rows, values)
            values += seed_means(rows)
    except (ValueError, csv.Error, RecursionError):
        pass
    return values


def seed_means(rows: list[dict[str, Any]]) -> list[float]:
    """Means over rows that differ only in a seed-like column."""
    if not rows or not any(SEEDLIKE.match(str(k)) for k in rows[0]):
        return []
    groups: dict[tuple[str, ...], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows[:20_000]:
        key = tuple(str(v) for k, v in row.items() if not SEEDLIKE.match(str(k)) and number(v) is None)
        for k, v in row.items():
            if not SEEDLIKE.match(str(k)) and (value := number(v)) is not None:
                groups[key][str(k)].append(value)
    return [sum(v) / len(v) for group in groups.values() for v in group.values() if len(v) > 1]


def share_found(numbers: list[tuple[float, float]], pool: list[float]) -> float:
    def found(x: float, unit: float) -> bool:
        for scale in (1.0, 100.0, 0.01):
            low, high = (x - unit * 0.501) / scale, (x + unit * 0.501) / scale
            i = bisect.bisect_left(pool, low)
            if i < len(pool) and pool[i] <= high:
                return True
        return False

    return sum(found(x, u) for x, u in numbers) / len(numbers) if numbers else 0.0


def examine(info: dict[str, Any]) -> dict[str, Any] | None:
    name, commit = info["nameWithOwner"], info["defaultBranchRef"]["target"]["oid"]
    files = list_files(name, commit)
    tex = sorted((p for p, s in files if p.lower().endswith((".tex", ".ltx")) and 200 < s < MAX_FILE))[:25]
    results = [
        (p, s)
        for p, s in files
        if p.lower().endswith(RESULT_EXT)
        and 40 < s < MAX_FILE
        and RESULT_HINT.search(p)
        and not SKIP.search(p)
    ]
    if not tex or not results:
        return None
    results.sort(key=lambda r: (not re.search(r"summary|table|aggregate|final|metric", r[0], re.I), r[1]))
    chosen, total = [], 0
    for path, size in results[:MAX_FILES]:
        if total + size > MAX_TOTAL:
            break
        chosen.append(path)
        total += size
    texts = read_blobs(name, commit, tex + chosen)
    tables = [t for p in tex for t in table_numbers(texts.get(p, ""))]
    numbers = [n for t in tables for n in t]
    if len(numbers) < 8:
        return None
    pool = sorted(v for p in chosen for v in stored_values(p, texts.get(p, "")))
    rng = random.Random(name)
    shifted = [(x + rng.choice((-1, 1)) * rng.randint(3, 40) * u, u) for x, u in numbers for _ in range(5)]
    return {
        "project": name,
        "commit": commit,
        "stars": info["stargazerCount"],
        "license": (info.get("licenseInfo") or {}).get("spdxId"),
        "tables": len(tables),
        "testable_numbers": len(numbers),
        "result_files": len(results),
        "stored_values": len(pool),
        "found": round(share_found(numbers, pool), 3),
        "by_chance": round(share_found(shifted, pool), 3),
    }


def main(output: Path) -> None:
    started = time.time()
    names: set[str] = set()
    for query in QUERIES:
        names |= search(query)
    print(f"{len(names)} repositories from {len(QUERIES)} searches, {time.time() - started:.0f}s", flush=True)
    ordered = sorted(names)
    chunks = [ordered[i : i + 40] for i in range(0, len(ordered), 40)]
    with ThreadPoolExecutor(8) as pool:
        infos = {k: v for part in pool.map(describe, chunks) for k, v in part.items() if not v["isFork"]}
        print(f"{len(infos)} are not forks, {time.time() - started:.0f}s", flush=True)
        found = []
        for i, row in enumerate(pool.map(safe_examine, infos.values()), 1):
            if row:
                found.append(row)
            if i % 50 == 0:
                print(
                    f"  {i} examined, {len(found)} with a paper and results, {time.time() - started:.0f}s",
                    flush=True,
                )
    for row in found:
        row["qualifies"] = row["found"] >= 0.30 and row["found"] - row["by_chance"] >= 0.20
    found.sort(key=lambda r: r["project"].lower())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps({"queries": QUERIES, "searched": len(names), "projects": found}, indent=1), "utf-8"
    )
    print(
        f"{len(found)} with a paper and results, {sum(r['qualifies'] for r in found)} qualify, "
        f"{time.time() - started:.0f}s",
        flush=True,
    )


def safe_examine(info: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return examine(info)
    except (subprocess.TimeoutExpired, KeyError, TypeError, ValueError) as error:
        print(f"  skipped {info.get('nameWithOwner')}: {type(error).__name__}", flush=True)
        return None


if __name__ == "__main__":
    main(Path(sys.argv[1]))
