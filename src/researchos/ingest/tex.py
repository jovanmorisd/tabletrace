"""The LaTeX basics: included files, comments, braces, macros, and plain text.

LaTeX source is never executed. TeX can read files and start programs, so a stranger's paper must not
be compiled. This module only ever treats the source as text.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from pylatexenc.latex2text import LatexNodes2Text

from researchos.model import Span

MAX_SOURCE = 5_000_000  # characters in all files together
MAX_INCLUDE_DEPTH = 10
MAX_ARGUMENT = 200_000  # characters scanned for a closing brace
MAX_EXPANSIONS = 200  # macro replacements in one piece of text
MAX_TEXT = 20_000  # characters converted at once

# Commands whose arguments are not text, and commands of which one argument is the text.
# Spec letters: s = *, o = [optional], m = {mandatory}. _KEEP also says which argument to keep.
_CITES = "cite citep citet citealp citealt citeauthor citeyear autocite parencite textcite"
_REFERENCES = "ref cref Cref eqref autoref label tnote footnote footnotetext index"
_SPACING = "vspace hspace phantom hphantom vphantom color rowcolor cellcolor"
_SETTINGS = "arrayrulecolor columncolor pagecolor setlength addtolength"
_DROP = {
    **dict.fromkeys(_CITES.split(), "soom"),
    **dict.fromkeys(_REFERENCES.split(), "om"),
    **dict.fromkeys(_SPACING.split(), "som"),
    **dict.fromkeys(_SETTINGS.split(), "om"),
    "footnotemark": "o",
    "rule": "omm",
    "fontsize": "mm",
}
_KEEP = {
    "textcolor": ("omm", 2), "colorbox": ("omm", 2), "fcolorbox": ("ommm", 3), "rotatebox": ("omm", 2),
    "scalebox": ("mom", 2), "resizebox": ("smmm", 3), "raisebox": ("moom", 3), "makebox": ("oom", 2),
    "parbox": ("ooomm", 4), "adjustbox": ("mm", 1), "makecell": ("som", 2), "shortstack": ("om", 1),
    "thead": ("som", 2), "rothead": ("som", 2), "num": ("om", 1), "SI": ("omom", 1), "qty": ("omm", 1),
    "rlap": ("m", 0), "llap": ("m", 0), "clap": ("m", 0), "mathrlap": ("m", 0), "ensuremath": ("m", 0),
    "href": ("mm", 1), "hyperref": ("om", 1), "diagbox": ("omm", 1), "tablenum": ("om", 1),
    "multicolumn": ("mmm", 2), "multirow": ("omomom", 5), "texttt": ("m", 0), "textsf": ("m", 0),
    "textup": ("m", 0), "textmd": ("m", 0), "mbox": ("m", 0),
}  # fmt: skip
_TICK = r"\\(?:checkmark|cmark|ding\s*\{5[12]\})(?![A-Za-z])"
_CROSS = r"\\(?:xmark|ding\s*\{5[56]\})(?![A-Za-z])"
_VERBATIM = re.compile(r"\\verb\*?([^\sA-Za-z*])(.*?)\1")

# How many arguments come before the table body: o = [optional], m = {mandatory}.
TABULAR_ARGS = {
    "tabular": "om", "tabular*": "mom", "tabularx": "mom", "tabulary": "mm", "longtable": "om",
    "longtable*": "om", "supertabular": "m", "xltabular": "omm", "tblr": "om", "longtblr": "om",
    "NiceTabular": "omo", "tabu": "m", "deluxetable": "m",
}  # fmt: skip

_COMMENT = re.compile(r"\\(?:url|href|path)\{[^{}\n]*\}|(?<!\\)(?:\\\\)*(%[^\n]*)")
_HIDDEN = re.compile(
    r"\\begin\{(comment|verbatim|lstlisting|minted)\*?\}.*?\\end\{\1\*?\}|\\iffalse\b.*?\\fi\b", re.DOTALL
)
_INCLUDE = re.compile(r"\\(?:input|include|subfile|subfileinclude)\s*(?:\{([^{}\n]+)\}|([\w./-]+))")
_DEFINITION = re.compile(
    r"\\(?:(?:re)?newcommand|providecommand|DeclareRobustCommand)\*?\s*(?:\{\s*\\([A-Za-z]+)\s*\}|\\([A-Za-z]+))"
    r"\s*(?:\[(\d)\])?\s*(?:\[([^\[\]]*)\])?\s*(?=\{)|\\def\s*\\([A-Za-z]+)\s*((?:#\d)*)\s*(?=\{)"
)
ROW_END = re.compile(r"\\\\\*?(?:\s*\[[^\[\]]*\])?|\\tabularnewline\b(?:\[[^\[\]]*\])?|\\cr\b")


@dataclass(slots=True)
class Source:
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

    def finish(self) -> Source:
        self.text = "".join(self.pieces)
        return self

    def span(self, start: int, end: int) -> Span:
        i = max(bisect_right(self.starts, start) - 1, 0)
        file, offset = self.origins[i]
        shift = offset - self.starts[i]
        return Span(file, start + shift, end + shift)


def splice(path: Path, base: Path, root: Path, source: Source, parents: tuple[Path, ...]) -> None:
    if path in parents or len(parents) > MAX_INCLUDE_DEPTH or not path.is_relative_to(root):
        return
    try:
        text = hide_comments(path.read_text("utf-8", errors="replace"))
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
            splice(target, base, root, source, (*parents, path))
            done = match.end()
    source.add(text[done:], name, done)


def _resolve(reference: str, base: Path, here: Path) -> Path | None:
    for folder in (base, here):
        for candidate in (reference, f"{reference}.tex"):
            path = (folder / candidate).resolve()
            if path.is_file():
                return path
    return None


def hide_comments(text: str) -> str:
    """Replace comments and disabled blocks with spaces, so that positions do not move."""

    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match[0])

    def comment(match: re.Match[str]) -> str:
        return match[0] if match[1] is None else match[0][: -len(match[1])] + " " * len(match[1])

    return _HIDDEN.sub(blank, _COMMENT.sub(comment, text))


def closing(text: str, start: int, pair: str = "{}") -> int | None:
    """Index just past the bracket that closes the one at `start`, or None if it never closes."""
    opens, closes = pair[0], pair[1]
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


def arguments(text: str, at: int, spec: str) -> tuple[list[tuple[int, int] | None], int] | None:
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
            end = closing(text, i, "[]") if char == "[" else None
            ranges.append((i + 1, end - 1) if end else None)
            at = end or at
        elif char == "{":
            end = closing(text, i)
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
class Macro:
    spec: str
    default: str
    body: str


def definitions(text: str) -> dict[str, Macro]:
    macros: dict[str, Macro] = {}
    for match in _DEFINITION.finditer(text):
        end = closing(text, match.end())
        name = match[1] or match[2] or match[5]
        if end is None or name in TABULAR_ARGS or name in _KEEP or name in _DROP:
            continue
        count = int(match[3] or 0) if not match[5] else len(match[6]) // 2
        optional = match[4] is not None
        spec = ("o" + "m" * (count - 1)) if optional and count else "m" * count
        macros[name] = Macro(spec, match[4] or "", text[match.end() + 1 : end - 1])
    return macros


def _fill(body: str, values: list[str]) -> str:
    """Put a macro's arguments in place of #1, #2 and so on."""

    def value(match: re.Match[str]) -> str:
        number = int(match[1])
        return values[number - 1] if 0 < number <= len(values) else ""

    return re.sub(r"#(\d)", value, body)


def expand(text: str, macros: dict[str, Macro]) -> str:
    """Replace the paper's own macros by their definitions, with a limit so endless ones stop."""
    at = 0
    for _ in range(MAX_EXPANSIONS):
        match = next((m for m in re.compile(r"\\([A-Za-z]+)").finditer(text, at) if m[1] in macros), None)
        if match is None or len(text) > MAX_TEXT:
            break
        macro = macros[match[1]]
        parsed = arguments(text, match.end(), macro.spec)
        if parsed is None:
            at = match.end()
            continue
        ranges, end = parsed
        values = [text[r[0] : r[1]] if r else macro.default for r in ranges]
        body = _fill(macro.body, values)
        text = text[: match.start()] + body + ("{}" if body[-1:].isalpha() else "") + text[end:]
        at = match.start()
    return text


@lru_cache(maxsize=50_000)
def plain_text(latex: str) -> str:
    """The words and numbers a reader sees in a piece of LaTeX, without the formatting."""
    text = _VERBATIM.sub(lambda m: re.sub(r"([#$%&_{}])", r"\\\1", m[2]), latex[:MAX_TEXT])
    text = re.sub(_CROSS, "✗", re.sub(_TICK, "✓", text))
    text = _strip_commands(text)
    text = re.sub(
        r"\\begin\{\w+\*?\}(?:\s*\[[^\]]*\])?(?:\s*\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})?|\\end\{\w+\*?\}",
        " ",
        text,
    )
    text = ROW_END.sub(" ", text)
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
        parsed = arguments(text, match.end(), spec)
        out.append(text[at : match.start()])
        if parsed is None:
            at = match.end()
            continue
        ranges, at = parsed
        kept = ranges[keep] if keep is not None else None
        out.append(_strip_commands(text[kept[0] : kept[1]]) if kept else " ")
    out.append(text[at:])
    return "".join(out)
