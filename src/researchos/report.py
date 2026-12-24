"""Write a check as one HTML page that needs nothing else: no server, no network, no other files.

Everything that comes from the paper or the results is untrusted text and passes through `escape`. As a
second line of defence, the page's own security policy allows only the one script written here.
"""

from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

from researchos.check import LABELS, Check, Finding, Status, problems
from researchos.model import Cell, Table

_STYLE = Path(__file__).with_name("report.css").read_text(encoding="utf-8")
_SCRIPT = Path(__file__).with_name("report.js").read_text(encoding="utf-8")

_ONE: dict[Status, str] = {
    "wrong": "Doesn't match",
    "rounding": "Rounding",
    "unsure": "Unsure",
    "not found": "Not found",
    "match": "Matches",
}


def render(check: Check) -> str:
    allowed = b64encode(sha256(_SCRIPT.encode()).digest()).decode()
    policy = f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{allowed}'; base-uri 'none'"
    numbered = {(f.table, f.row, f.col, f.part): (i, f) for i, f in enumerate(check.findings, 1)}
    order = {id(f): i for i, f in enumerate(check.findings, 1)}
    listed = problems(check.findings)
    first = order[id(next(iter(listed or [f for f in check.findings if f.link]), check.findings[0]))]
    tables = "".join(_table(n, table, numbered) for n, table in enumerate(check.tables))
    evidence = "".join(_evidence(i, f, check, i == first) for i, f in enumerate(check.findings, 1))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Number check of {escape(check.paper)}</title>
<style>{_STYLE}</style>
</head>
<body>
<header>
<h1>{escape(_headline(check))}</h1>
<p>{len(check.findings)} numbers in {escape(check.paper)}, checked against {check.files} result
{"file" if check.files == 1 else "files"} in {escape(check.results)}.</p>
{_legend(check)}
</header>
<main>
<div class="paper">
{_problems(listed, order, check)}
{tables}
{_skipped(check)}
</div>
<aside aria-label="Evidence for the selected number" aria-live="polite">
{evidence}
</aside>
</main>
<script>{_SCRIPT}</script>
</body>
</html>
"""


def _headline(check: Check) -> str:
    wrong = check.counts["wrong"]
    if not wrong:
        return "No number contradicts your results"
    return (
        "1 number doesn't match your results" if wrong == 1 else f"{wrong} numbers don't match your results"
    )


def _legend(check: Check) -> str:
    items = "".join(
        f'<li><span class="mark {_class(status)}">{check.counts[status]}</span> {escape(label)}</li>'
        for status, label in LABELS.items()
        if check.counts[status]
    )
    return f'<ul class="legend">{items}</ul>'


def _problems(listed: list[Finding], order: dict[int, int], check: Check) -> str:
    if not listed:
        return ""
    items = "".join(
        f'<li><button type="button" class="problem" aria-controls="e{order[id(f)]}">'
        f'<span class="mark {_class(f.status)}">{escape(f.printed.text.strip())}</span>'
        f"<span><b>{escape(_name(check, f))}</b> {escape(f.sentence)} {escape(f.reason)}</span></button></li>"
        for f in listed
    )
    return f'<section class="problems"><h2>Look at these first</h2><ul>{items}</ul></section>'


def _table(number: int, table: Table, numbered: dict[tuple[int, int, int, str], tuple[int, Finding]]) -> str:
    rows = []
    for r in range(table.height):
        cells = []
        for c in range(table.width):
            cell = table.cell(r, c)
            if cell is None:
                cells.append("<td></td>")
            elif (cell.row, cell.col) == (r, c):
                cells.append(_cell(number, table, cell, numbered))
        rows.append(f"<tr{' class=ruled' if r == table.header_rows else ''}>{''.join(cells)}</tr>")
    caption = escape(table.caption or table.name)
    return (
        f'<div class="scroll" tabindex="0" role="region" aria-label="{caption}">'
        f"<table><caption>{caption}</caption>{''.join(rows)}</table></div>"
    )


def _cell(
    number: int, table: Table, cell: Cell, numbered: dict[tuple[int, int, int, str], tuple[int, Finding]]
) -> str:
    text, done, content = cell.text, 0, ""
    spots = []
    for i, printed in enumerate(cell.numbers):
        part = str(i) if i else ""
        spots.append((printed, part))
        if printed.spread:
            spots.append((printed.spread, part + "±"))
    for printed, part in spots:
        known = numbered.get((number, cell.row, cell.col, part))
        if known is None or printed.start < done or text[printed.start : printed.end] != printed.text:
            continue
        i, finding = known
        content += escape(text[done : printed.start])
        content += (
            f'<button type="button" class="mark {_class(finding.status)}" aria-controls="e{i}"'
            f' aria-label="{escape(printed.text.strip())}, {_ONE[finding.status].lower()}">'
            f"{escape(printed.text)}</button>"
        )
        done = printed.end
    content += escape(text[done:])
    if cell.bold:
        content = f"<b>{content}</b>"
    rows = min(cell.row_span, table.height - cell.row)
    cols = min(cell.col_span, table.width - cell.col)
    size = (f' rowspan="{rows}"' if rows > 1 else "") + (f' colspan="{cols}"' if cols > 1 else "")
    if cell.row < table.header_rows:
        return f'<th scope="col"{size}>{content}</th>'
    if cell.col < table.header_cols:
        return f'<th scope="row"{size}>{content}</th>'
    return f"<td{size}>{content}</td>"


def _evidence(i: int, finding: Finding, check: Check, shown: bool) -> str:
    facts = [("In the paper", f"{finding.file}, line {finding.line}")]
    if finding.link:
        leaf = finding.link.leaf
        about = ", ".join(dict.fromkeys(value for _, value in leaf.settings))
        facts += [("Experiment", about), ("In the results", leaf.file), ("Stored under", leaf.pointer)]
        if finding.link.scale != 1:
            facts.append(("Unit", f"stored value × {finding.link.scale:g}"))
    listed = "".join(f"<dt>{name}</dt><dd>{escape(value)}</dd>" for name, value in facts)
    reason = f"<p><strong>{escape(finding.reason)}</strong></p>" if finding.reason else ""
    return (
        f'<section id="e{i}"{"" if shown else " hidden"}>'
        f'<p class="verdict {_class(finding.status)}">{_ONE[finding.status]}</p>'
        f"<h2>{escape(_name(check, finding))}</h2>"
        f"<p>{escape(finding.sentence)}</p>{reason}{_strip(finding)}<dl>{listed}</dl></section>"
    )


def _strip(finding: Finding) -> str:
    """The printed and the stored value on one line, with every run that went into an average as a dot."""
    if finding.value is None or not finding.link:
        return ""
    printed, stored, scale = finding.printed.value, finding.value, finding.link.scale
    # The spread of several runs isn't itself on the scale of those runs.
    runs = [run.value * scale for run in finding.runs] if not finding.link.leaf.how.startswith("s") else []
    if not runs and finding.status not in ("wrong", "rounding"):
        return ""
    low, high = min(printed, stored, *runs), max(printed, stored, *runs)
    if low == high:
        return ""

    def x(value: float) -> str:
        return f"{20 + 260 * (value - low) / (high - low):.1f}"

    dots = "".join(f'<circle cx="{x(v)}" cy="40" r="5"/>' for v in runs)
    # Labels sit above and below the line, so they can't run into each other.
    side = {True: "start", False: "end"}
    here, there = float(x(printed)) < 150, float(x(stored)) < 150
    what = f"Printed {finding.printed.text.strip()}, stored {stored:.7g}"
    if runs:
        what += f", {len(runs)} runs from {min(runs):.7g} to {max(runs):.7g}"
    return (
        f'<svg class="{_class(finding.status)}" viewBox="0 0 300 80" role="img" aria-label="{escape(what)}">'
        f'<line x1="10" x2="290" y1="40" y2="40"/>{dots}'
        f'<path class="printed" d="M{x(printed)} 22V52"/>'
        f'<text class="printed" x="{x(printed)}" y="15" text-anchor="{side[here]}">'
        f"printed {escape(finding.printed.text.strip())}</text>"
        f'<path class="stored" d="M{x(stored)} 28V58"/>'
        f'<text class="stored" x="{x(stored)}" y="73" text-anchor="{side[there]}">'
        f"{'average' if finding.link.leaf.how == 'mean' else 'stored'} {stored:.6g}</text></svg>"
        + ('<p class="note">Each dot is one run.</p>' if runs else "")
    )


def _skipped(check: Check) -> str:
    if not check.skipped:
        return ""
    items = "".join(f"<li>{escape(name)}: {escape(why)}</li>" for name, why in check.skipped.items())
    count = len(check.skipped)
    return f"<details><summary>{count} result files could not be used</summary><ul>{items}</ul></details>"


def _name(check: Check, finding: Finding) -> str:
    return ", ".join(filter(None, check.names(finding))) or "Unnamed number"


def _class(status: Status) -> str:
    return status.replace(" ", "-")
