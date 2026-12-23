# 1. Reading tables out of LaTeX

**Problem.** Turn the source of a paper into grids of cells, and remember where every cell sits in the
file, so that a finding can later be highlighted in the author's own text.

## Intuition

LaTeX is a programming language: in general you only know what a paper prints after running it. Running
an unknown paper is unsafe, so we *read* it instead. We follow the small part of LaTeX that tables use and
leave alone whatever we don't understand.

## The rule that keeps positions right

Removing a comment moves everything after it. So nothing is ever removed: a comment is replaced by the same
number of spaces. If `f` is any such step, `len(f(text)) == len(text)`, and a position in the cleaned text
is also a position in the original. Included files are joined into one long text, together with a sorted list
of starting points. A binary search in that list turns a position back into (file, offset).

*Worked example.* `93.1 % old: 92.0` becomes `93.1` followed by spaces up to the same length. The next line
still starts at the same offset, and "92.0" can no longer be mistaken for a result.

## In the code

1. [`splice`](../../src/researchos/ingest/tex.py) follows `\input` and `\include`. It refuses paths outside
   the project and files that include each other in a circle.
2. [`hide_comments`](../../src/researchos/ingest/tex.py) blanks comments.
   [`Source`](../../src/researchos/ingest/tex.py) maps positions back to files.
3. [`definitions`](../../src/researchos/ingest/tex.py) collects the author's own macros and
   [`expand`](../../src/researchos/ingest/tex.py) fills them in for reading, never in the source.
4. [`read_tables`](../../src/researchos/ingest/latex.py) finds the environments and splits rows at `\\` and
   cells at `&`, but only outside braces. A merged cell fills several grid places with the same
   [`Cell`](../../src/researchos/model.py).
5. [`find_headers`](../../src/researchos/ingest/headers.py) decides which rows and columns are labels, from
   rules such as `\midrule` and from where the numbers begin.

Finding the matching brace is a counter that goes up at `{` and down at `}`. It takes time proportional to the
length of the text and needs no stack, because there is only one kind of bracket.

## Trade-offs

| Choice | Gain | Price |
|---|---|---|
| Read instead of compile | Safe, fast, exact positions | Tables built by unusual macros are missed |
| Blank instead of delete | Positions stay true | Slightly more text to scan |
| Header rules instead of a model | Same answer every time, easy to test | Rare layouts need a new rule |

## Exercises

1. Why must `\%` survive `hide_comments`? Write the test before you look at `tests/test_latex.py`.
2. What goes wrong if cells are split at every `&`, including inside `\text{a \& b}` or a nested table?
3. Positions count a Windows line ending as one character. What must an editor plugin do about that?

## Interview questions

- *Why not use regular expressions for everything?* Nested braces are not a regular language: no regular
  expression can match arbitrary depth. A counter can.
- *How do you handle hostile input?* Nothing is executed, paths are checked after resolving them, and
  including files in a circle is detected.
- *How would you test a parser?* With examples for each rule, and with generated input that checks
  properties, for instance that every cell's span contains the cell's text.
