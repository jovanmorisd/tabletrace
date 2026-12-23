"""Read the tables in a LaTeX paper as grids, without running LaTeX.

The source is never executed: TeX can read files and start programs, so a stranger's paper must not
be compiled. Instead this module splices included files together, hides comments, and walks each
table body character by character, keeping the position of every cell so it can be highlighted later.
Positions count characters of the text as Python reads it, with line endings normalised.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from pylatexenc.latex2text import LatexNodes2Text

from researchos.extract.numbers import read_numbers
from researchos.model import Cell, Span, Table

MAX_SOURCE = 5_000_000  # characters in all files together
MAX_INCLUDE_DEPTH = 10
MAX_ARGUMENT = 200_000  # characters scanned for a closing brace
MAX_EXPANSIONS = 200  # macro replacements in one cell
MAX_CELL = 20_000
MAX_WIDTH = 200

# How many arguments come before the table body: o = [optional], m = {mandatory}.
_TABULAR_ARGS = {
    "tabular": "om", "tabular*": "mom", "tabularx": "mom", "tabulary": "mm", "longtable": "om",
    "longtable*": "om", "supertabular": "m", "xltabular": "omm", "tblr": "om", "longtblr": "om",
    "NiceTabular": "omo", "tabu": "m", "deluxetable": "m",
}  # fmt: skip
_FLOATS = {
    "table",
    "table*",
    "wraptable",
    "sidewaystable",
    "sidewaystable*",
    "figure",
    "figure*",
    "margintable",
}

# Formatting commands whose argument is not cell text, and commands of which one argument is the text.
_DROP = {
    **dict.fromkeys("cite citep citet citealp citealt citeauthor citeyear autocite parencite textcite".split(), "soom"),
    **dict.fromkeys("ref cref Cref eqref autoref label tnote footnote footnotetext index".split(), "om"),
    **dict.fromkeys("vspace hspace phantom hphantom vphantom color rowcolor cellcolor".split(), "som"),
    **dict.fromkeys("arrayrulecolor columncolor pagecolor setlength addtolength".split(), "om"),
    "footnotemark": "o", "rule": "omm", "fontsize": "mm",
}  # fmt: skip
_KEEP = {
    "textcolor": ("omm", 2), "colorbox": ("omm", 2), "fcolorbox": ("ommm", 3), "rotatebox": ("omm", 2),
    "scalebox": ("mom", 2), "resizebox": ("smmm", 3), "raisebox": ("moom", 3), "makebox": ("oom", 2),
    "parbox": ("ooomm", 4), "adjustbox": ("mm", 1), "makecell": ("som", 2), "shortstack": ("om", 1),
    "thead": ("som", 2), "rothead": ("som", 2), "num": ("om", 1), "SI": ("omom", 1), "qty": ("omm", 1),
    "rlap": ("m", 0), "llap": ("m", 0), "clap": ("m", 0), "mathrlap": ("m", 0), "ensuremath": ("m", 0),
    "href": ("mm", 1), "hyperref": ("om", 1), "diagbox": ("omm", 1), "tablenum": ("om", 1),
    "multicolumn": ("mmm", 2), "multirow": ("omomom", 5),
}  # fmt: skip

_COMMENT = re.compile(r"\\(?:url|href|path)\{[^{}\n]*\}|(?<!\\)(?:\\\\)*(%[^\n]*)")
_HIDDEN = re.compile(
    r"\\begin\{(comment|verbatim|lstlisting|minted)\*?\}.*?\\end\{\1\*?\}|\\iffalse\b.*?\\fi\b", re.DOTALL
)
_INCLUDE = re.compile(r"\\(?:input|include|subfile|subfileinclude)\s*(?:\{([^{}\n]+)\}|([\w./-]+))")
_ENVIRONMENT = re.compile(r"\\(begin|end)\s*\{([A-Za-z]+\*?)\}")
_DEFINITION = re.compile(
    r"\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand)\*?\s*(?:\{\s*\\([A-Za-z]+)\s*\}|\\([A-Za-z]+))"
    r"\s*(?:\[(\d)\])?\s*(?:\[([^\[\]]*)\])?\s*(?=\{)|\\def\s*\\([A-Za-z]+)\s*((?:#\d)*)\s*(?=\{)"
)
_ROW_END = re.compile(r"\\\\\*?(?:\s*\[[^\[\]]*\])?|\\tabularnewline\b(?:\[[^\[\]]*\])?|\\cr\b")
_FULL_RULE = (
    r"toprule|midrule|bottomrule|hline|firsthline|lasthline|hdashline|Xhline|specialrule|heavyrule|tophline"
)
_ROW_START = re.compile(
    rf"\s*\\(?:(?P<full>{_FULL_RULE})|cmidrule|cline|cdashline|addlinespace|morecmidrules|rowcolor|noalign|"
    r"arrayrulecolor|rowfont|endhead|endfoot|endlastfoot|endfirsthead|centering|small|footnotesize|scriptsize|"
    r"tiny|normalsize|rowstyle|SetRow|SetHline|hhline)(?![A-Za-z])"
)
_PLACEHOLDER = re.compile(r"[-–—/.*†‡ ]+|n\.?/?a\.?|nan|oom|err(?:or)?|fail(?:ed)?|tbd|\?+", re.IGNORECASE)
_BOLD = re.compile(r"\\(?:textbf|mathbf|bm|boldsymbol|bfseries|bf|pmb)(?![A-Za-z])")


# ---------------------------------------------------------------------------------------------- source


@dataclass(slots=True)
class _Source:
    """The paper with included files spliced in, able to say which file a character came from."""

    text: str = ""
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    starts: list[int] = field(default_factory=list)
    origins: list[tuple[str, int]] = field(default_factory=list)

    def add(self, text: str, file: str, offset: int) -> None:
        self.starts.append(self.length)
        self.origins.append((file, offset))
        self.pieces.append(text)
        self.length += len(text)

    def finish(self) -> _Source:
        self.text = "".join(self.pieces)
        return self

    def span(self, start: int, end: int) -> Span:
        i = max(bisect_right(self.starts, start) - 1, 0)
        file, offset = self.origins[i]
        shift = offset - self.starts[i]
        return Span(file, start + shift, end + shift)


def read_paper(main: Path, root: Path | None = None) -> list[Table]:
    """Tables in a paper, following included files. Files outside `root` are never opened."""
    root = (root or main.parent).resolve()
    source = _Source()
    _splice(main.resolve(), main.resolve().parent, root, source, ())
    return _tables(source.finish())


def read_tables(text: str, file: str = "main.tex") -> list[Table]:
    """Tables in one piece of LaTeX."""
    source = _Source()
    source.add(_hide_comments(text[:MAX_SOURCE]), file, 0)
    return _tables(source.finish())


def _splice(path: Path, base: Path, root: Path, source: _Source, parents: tuple[Path, ...]) -> None:
    if path in parents or len(parents) > MAX_INCLUDE_DEPTH or not path.is_relative_to(root):
        return
    try:
        text = _hide_comments(path.read_text("utf-8", errors="replace"))
    except OSError:
        return
    name = (
        path.relative_to(base).as_posix() if path.is_relative_to(base) else path.relative_to(root).as_posix()
    )
    done = 0
    for match in _INCLUDE.finditer(text):
        if source.length + len(text) > MAX_SOURCE:
            return
        target = _resolve((match[1] or match[2]).strip(), base, path.parent)
        if target:
            source.add(text[done : match.start()], name, done)
            _splice(target, base, root, source, (*parents, path))
            done = match.end()
    source.add(text[done:], name, done)


def _resolve(reference: str, base: Path, here: Path) -> Path | None:
    for folder in (base, here):
        for candidate in (reference, f"{reference}.tex"):
            path = (folder / candidate).resolve()
            if path.is_file():
                return path
    return None


def _hide_comments(text: str) -> str:
    """Replace comments and disabled blocks with spaces, so that positions do not move."""

    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match[0])

    def comment(match: re.Match[str]) -> str:
        return match[0] if match[1] is None else match[0][: -len(match[1])] + " " * len(match[1])

    return _HIDDEN.sub(blank, _COMMENT.sub(comment, text))


# ------------------------------------------------------------------------------------ braces and macros


def _closing(text: str, start: int, pair: str = "{}") -> int | None:
    """Index just past the bracket that closes the one at `start`, or None if it never closes."""
    opens, closes = pair
    depth, i, stop = 0, start, min(len(text), start + MAX_ARGUMENT)
    while i < stop:
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char == opens:
            depth += 1
        elif char == closes:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return None


def _arguments(text: str, at: int, spec: str) -> tuple[list[tuple[int, int] | None], int] | None:
    """Ranges of a command's arguments and where they end. Spec letters: s = *, o = [..], m = {..}."""
    ranges: list[tuple[int, int] | None] = []
    for kind in spec:
        i = at
        while i < len(text) and text[i].isspace():
            i += 1
        char = text[i : i + 1]
        if kind == "s":
            ranges.append(None)
            at = i + 1 if char == "*" else at
        elif kind == "o":
            end = _closing(text, i, "[]") if char == "[" else None
            ranges.append((i + 1, end - 1) if end else None)
            at = end or at
        elif char == "{":
            end = _closing(text, i)
            if end is None:
                return None
            ranges.append((i + 1, end - 1))
            at = end
        elif char:  # a single character or command stands for the argument, as in \frac12
            token = re.compile(r"\\[A-Za-z]+|\\?.", re.DOTALL).match(text, i)
            end = token.end() if token else i + 1
            ranges.append((i, end))
            at = end
        else:
            return None
    return ranges, at


@dataclass(frozen=True, slots=True)
class _Macro:
    spec: str
    default: str
    body: str


def _definitions(text: str) -> dict[str, _Macro]:
    macros: dict[str, _Macro] = {}
    for match in _DEFINITION.finditer(text):
        end = _closing(text, match.end())
        name = match[1] or match[2] or match[5]
        if end is None or name in _TABULAR_ARGS or name in _KEEP or name in _DROP:
            continue
        count = int(match[3] or 0) if not match[5] else len(match[6]) // 2
        optional = match[4] is not None
        spec = ("o" + "m" * (count - 1)) if optional and count else "m" * count
        macros[name] = _Macro(spec, match[4] or "", text[match.end() + 1 : end - 1])
    return macros


def _expand(text: str, macros: dict[str, _Macro]) -> str:
    """Replace the paper's own macros by their definitions, with a limit so endless ones stop."""
    at = 0
    for _ in range(MAX_EXPANSIONS):
        match = next((m for m in re.compile(r"\\([A-Za-z]+)").finditer(text, at) if m[1] in macros), None)
        if match is None or len(text) > MAX_CELL:
            break
        macro = macros[match[1]]
        parsed = _arguments(text, match.end(), macro.spec)
        if parsed is None:
            at = match.end()
            continue
        ranges, end = parsed
        values = [text[r[0] : r[1]] if r else macro.default for r in ranges]
        body = re.sub(
            r"#(\d)", lambda m, v=values: v[int(m[1]) - 1] if int(m[1]) <= len(v) else "", macro.body
        )
        text = text[: match.start()] + body + ("{}" if body[-1:].isalpha() else "") + text[end:]
        at = match.start()
    return text


# ---------------------------------------------------------------------------------------- cell to text


@lru_cache(maxsize=50_000)
def plain_text(latex: str) -> str:
    """The words and numbers a reader sees in a piece of LaTeX, without the formatting."""
    text = _strip_commands(latex[:MAX_CELL])
    text = re.sub(
        r"\\begin\{\w+\*?\}(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})?|\\end\{\w+\*?\}",
        " ",
        text,
    )
    text = _ROW_END.sub(" ", text)
    text = re.sub(r"(?<!10)[_^](?=\s*[{\\*†‡\d])", " ", text)  # keep 10^{-4}, open up 84.3_{\pm 0.2}
    try:
        text = LatexNodes2Text(math_mode="text", strict_latex_spaces=False).latex_to_text(
            text, tolerant_parsing=True
        )
    except Exception:  # the converter fails in many ways on broken LaTeX; the raw text still helps
        text = re.sub(r"\\[A-Za-z]+|[{}$]", " ", text)
    return " ".join(text.replace("\u2009", " ").split())


def _strip_commands(text: str) -> str:
    out: list[str] = []
    at = 0
    for match in re.compile(r"\\([A-Za-z]+)").finditer(text):
        if match.start() < at:
            continue
        name = match[1]
        if name not in _DROP and name not in _KEEP:
            continue
        spec, keep = (_DROP[name], None) if name in _DROP else _KEEP[name]
        parsed = _arguments(text, match.end(), spec)
        out.append(text[at : match.start()])
        if parsed is None:
            at = match.end()
            continue
        ranges, at = parsed
        kept = ranges[keep] if keep is not None else None
        out.append(_strip_commands(text[kept[0] : kept[1]]) if kept else " ")
    out.append(text[at:])
    return "".join(out)


# --------------------------------------------------------------------------------------------- tables


@dataclass(slots=True)
class _Environment:
    name: str
    start: int
    body: int
    end: int  # where \end begins
    parent: _Environment | None


def _environments(text: str) -> list[_Environment]:
    found: list[_Environment] = []
    stack: list[_Environment] = []
    for match in _ENVIRONMENT.finditer(text):
        name = match[2]
        if match[1] == "begin":
            stack.append(_Environment(name, match.start(), match.end(), -1, stack[-1] if stack else None))
        elif any(e.name == name for e in stack):
            while stack:
                closed = stack.pop()
                if closed.name == name:
                    closed.end = match.start()
                    found.append(closed)
                    break
    return sorted(found, key=lambda e: e.start)


def _ancestors(env: _Environment) -> Iterator[_Environment]:
    while env.parent:
        env = env.parent
        yield env


def _tables(source: _Source) -> list[Table]:
    text = source.text
    macros = _definitions(text)
    environments = _environments(text)
    grids = [
        e for e in environments
        if e.name in _TABULAR_ARGS and not any(a.name in _TABULAR_ARGS and a.end >= 0 for a in _ancestors(e))
    ]  # fmt: skip
    siblings: dict[int, int] = {}
    tables: list[Table] = []
    for number, env in enumerate(grids, 1):
        parsed = _arguments(text, env.body, _TABULAR_ARGS[env.name])
        if parsed is None or parsed[1] > env.end:
            continue
        holder = next((a for a in _ancestors(env) if a.name in _FLOATS and a.end >= 0), env)
        caption, label = _caption_and_label(text, holder, macros)
        table = _read_grid(source, parsed[1], env.end, macros)
        if table is None:
            continue
        shared = sum(1 for other in grids if holder is not env and holder.start < other.start < holder.end)
        siblings[holder.start] = siblings.get(holder.start, 0) + 1
        table.name = label or f"{source.span(env.start, env.end).file}#{number}"
        if shared > 1:
            table.name += f"#{siblings[holder.start]}"
        table.caption = caption
        table.span = source.span(env.start, env.end)
        tables.append(table)
    return tables


def _caption_and_label(text: str, holder: _Environment, macros: dict[str, _Macro]) -> tuple[str, str]:
    inside = text[holder.start : holder.end]
    caption = ""
    if match := re.search(r"\\caption(of)?\*?(?![A-Za-z])", inside):
        parsed = _arguments(inside, match.end(), "mom" if match[1] else "om")
        if parsed and (last := parsed[0][-1]):
            caption = plain_text(_expand(inside[last[0] : last[1]], macros))
    label = re.search(r"\\label\s*\{([^{}]+)\}", inside)
    return caption, label[1].strip() if label else ""


def _read_grid(source: _Source, start: int, end: int, macros: dict[str, _Macro]) -> Table | None:
    text = _hide_repeated_headers(source.text[start:end])
    grid: list[list[Cell | None]] = []
    ruled: list[bool] = []
    open_spans: dict[int, tuple[int, Cell]] = {}  # column -> rows still covered by a \multirow, and its cell
    rule = False
    for raw_cells in _split_rows(text):
        first_start, first_end = raw_cells[0]
        first_start, has_rule = _skip_rules(text, first_start, first_end)
        rule = rule or has_rule
        raw_cells[0] = (first_start, first_end)
        if len(raw_cells) == 1 and not text[first_start:first_end].strip():
            continue
        r, row = len(grid), []
        for a, b in raw_cells:
            c = len(row)
            if c >= MAX_WIDTH:
                break
            cell, up = _read_cell(source, text, start, a, b, r, c, macros)
            if not cell.text and c in open_spans and open_spans[c][0] > 0:
                cell = open_spans[c][1]
                open_spans[c] = (open_spans[c][0] - 1, cell)
            elif cell.row_span > 1:
                if up:
                    for above in range(max(0, r - cell.row_span + 1), r):
                        if c < len(grid[above]) and not (grid[above][c] and _text(grid[above][c])):
                            grid[above][c] = cell
                else:
                    open_spans[c] = (cell.row_span - 1, cell)
            else:
                open_spans.pop(c, None)
            row += [cell] * min(cell.col_span, MAX_WIDTH - c)
        grid.append(row)
        ruled.append(rule)
        rule = False
    if not grid:
        return None
    table = Table(name="", caption="", span=Span("", 0, 0), grid=grid)
    _find_headers(table, ruled)
    return table


def _text(cell: Cell | None) -> str:
    return cell.text if cell else ""


def _hide_repeated_headers(body: str) -> str:
    """A longtable repeats its header for later pages. Keep the first copy only."""

    def blank(match: re.Match[str]) -> str:
        return " " * len(match[0])

    if r"\endfirsthead" in body:
        body = re.sub(r"\\endfirsthead.*?\\endhead", blank, body, count=1, flags=re.DOTALL)
    body = re.sub(
        r"\\endhead.*?\\end(?:last)?foot(?![A-Za-z])(?:.*\\endlastfoot)?", blank, body, flags=re.DOTALL
    )
    for match in re.finditer(r"\\(caption|label)\*?(?![A-Za-z])", body):
        parsed = _arguments(body, match.end(), "om")
        if parsed:
            stop = parsed[1]
            tail = _ROW_END.match(body, stop) if match[1] == "caption" else None
            stop = tail.end() if tail else stop
            body = body[: match.start()] + " " * (stop - match.start()) + body[stop:]
    return body


def _split_rows(text: str) -> Iterator[list[tuple[int, int]]]:
    """Cell ranges for each row. Separators inside braces or nested environments do not count."""
    cells: list[tuple[int, int]] = []
    start, i, depth, nested = 0, 0, 0, 0
    while i < len(text):
        char = text[i]
        if char == "\\":
            if (env := _ENVIRONMENT.match(text, i)) is not None:
                nested = max(0, nested + (1 if env[1] == "begin" else -1))
                i = env.end()
            elif depth == 0 and nested == 0 and (end := _ROW_END.match(text, i)) is not None:
                cells.append((start, i))
                yield cells
                cells, start, i = [], end.end(), end.end()
            else:
                i += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == "&" and depth == 0 and nested == 0:
            cells.append((start, i))
            start = i + 1
        i += 1
    if text[start:].strip() or cells:
        cells.append((start, len(text)))
        yield cells


def _skip_rules(text: str, start: int, end: int) -> tuple[int, bool]:
    """Move past the lines and spacing commands that open a row, noting any full-width line."""
    full = False
    while match := _ROW_START.match(text, start, end):
        full = full or match["full"] is not None
        start = match.end()
        while start < end:  # arguments such as (lr){2-3}, [2pt] or {gray!20}
            i = start
            while i < end and text[i] == " ":
                i += 1
            closing = {"{": "{}", "[": "[]", "(": "()"}.get(text[i : i + 1])
            stop = _closing(text, i, closing) if closing else None
            if (
                stop is None
                or stop > end
                or match["full"] in ("toprule", "midrule", "bottomrule", "hline")
                and closing == "{}"
            ):
                break
            start = stop
    return start, full


def _read_cell(
    source: _Source,
    text: str,
    offset: int,
    start: int,
    end: int,
    row: int,
    col: int,
    macros: dict[str, _Macro],
) -> tuple[Cell, bool]:
    raw = text[start:end]
    start += len(raw) - len(raw.lstrip())
    end -= len(raw) - len(raw.rstrip())
    content = _expand(text[start : max(start, end)], macros)
    col_span, row_span, upward = 1, 1, False
    if (match := re.search(r"\\multicolumn(?![A-Za-z])", content)) and (
        parsed := _arguments(content, match.end(), "mmm")
    ):
        count, _, inner = (content[r[0] : r[1]] if r else "" for r in parsed[0])
        col_span = min(max(int(count) if count.strip().isdigit() else 1, 1), MAX_WIDTH)
        content = content[: match.start()] + inner + content[parsed[1] :]
    if (match := re.search(r"\\multirow(?:cell)?(?![A-Za-z])", content)) and (
        parsed := _arguments(content, match.end(), "omomom")
    ):
        count = content[slice(*(parsed[0][1] or (0, 0)))].strip()
        inner = content[slice(*(parsed[0][5] or (0, 0)))]
        rows = int(count) if re.fullmatch(r"-?\d{1,4}", count) else 1
        row_span, upward = max(abs(rows), 1), rows < 0
        content = content[: match.start()] + inner + content[parsed[1] :]
    words = plain_text(content)
    cell = Cell(
        row=row,
        col=col,
        text=words,
        span=source.span(offset + start, offset + max(start, end)),
        numbers=tuple(read_numbers(words)),
        bold=bool(_BOLD.search(content)),
        row_span=row_span,
        col_span=col_span,
    )
    return cell, upward


# --------------------------------------------------------------------------------------------- headers


def _find_headers(table: Table, ruled: list[bool]) -> None:
    height, width = table.height, table.width

    def numeric(row: int) -> bool:
        cells = [c for c in table.grid[row][1:] if c and c.text and not _PLACEHOLDER.fullmatch(c.text)]
        return bool(cells) and 2 * sum(1 for c in cells if c.numbers and not _wordy(c)) >= len(cells)

    def heading(row: int) -> str:
        """The text of a row that holds one label and nothing else, such as a section title."""
        cells = [c for i, c in enumerate(table.grid[row]) if c and c.text and c not in table.grid[row][:i]]
        alone = len(cells) == 1 and not (cells[0].numbers and cells[0].col > 0) and width > 1
        return cells[0].text if alone else ""

    first_rule = next((r for r in range(1, height) if ruled[r]), None)
    first_numeric = next((r for r in range(height) if numeric(r)), None)
    if first_numeric is None:
        rows = first_rule or 1
    elif first_numeric == 0:
        rows = first_rule if first_rule is not None and first_rule <= 2 else 0
    else:
        rows = min(first_rule, first_numeric) if first_rule else first_numeric
    while 0 < rows < height - 1 and not numeric(rows) and not heading(rows):
        rows += 1
    table.header_rows = min(rows, height)

    body = range(table.header_rows, height)
    columns = 0
    while columns < width - 1:
        cells = [c for r in body if (c := table.cell(r, columns)) and c.text and not heading(r)]
        if columns > 0 and (
            not cells or 2 * sum(1 for c in cells if c.numbers and not _wordy(c)) >= len(cells)
        ):
            break
        columns += 1
    table.header_cols = max(columns, 1)

    sections: dict[int, str] = {}
    current = ""
    for r in body:
        if title := heading(r):
            current = title
        elif current:
            sections[r] = current
    table.sections = sections or None
    for r in list(body)[1:]:  # a blank group label means "same as above"
        for c in range(table.header_cols - 1):
            if (
                c < len(table.grid[r])
                and not _text(table.grid[r][c])
                and not heading(r)
                and c < len(table.grid[r - 1])
            ):
                table.grid[r][c] = table.grid[r - 1][c]


def _wordy(cell: Cell) -> bool:
    """Is the cell mostly words, like 'ResNet 50', rather than a value like '84.3 ms'?"""
    return sum(ch.isalpha() for ch in cell.text) > 4 + sum(ch.isdigit() for ch in cell.text)
