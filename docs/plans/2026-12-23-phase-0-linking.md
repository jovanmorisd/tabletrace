# Phase 0 implementation plan: prove that linking works

> **For agentic workers:** use superpowers:executing-plans to work through this task by task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** link the numbers in LaTeX tables to the stored results they came from, automatically, and
measure how well that works on real public projects nobody tuned the method on.

**Architecture:** the whole results folder is read as one tree: folders, files, JSON keys and CSV rows
are all just levels. Levels whose branches look alike become attributes (model, dataset, seed). A
paper's table is then a pivot of that data, and linking means finding which attributes run down the
rows, which run across the columns, and which stay fixed. Every link carries a score: how unlikely the
match would be by accident.

**Tech stack:** Python 3.13, uv, numpy, scipy, pylatexenc, pydantic, pytest, hypothesis, ruff, mypy.

**Spec:** the approved product plan (private, `../docs/product-plan.md`), sections "How the linking
works" and "How we'll know it works".

## Global constraints

- Never compile LaTeX and never run code from a paper or a results folder. Never open files outside the
  folder the user named.
- The result is deterministic: the same input always gives the same links.
- No AI model is involved in Phase 0.
- Values propose links. Labels break ties and can veto, but a label alone never proves a match.
- Say "unlinked" when unsure. A wrong accusation costs more than a missed error.
- Targets on held-out real projects: at least 95% of automatic links right, at least 60% of linkable
  table numbers linked (below 40% means change approach), at most 1 false accusation per paper.
- Targets on planted errors: at least 50% caught without help, at least 90% in linked rows.
- Held-out projects are not opened until the linker is frozen, and are scored once.
- Errors found in other people's papers go in the private notes, never in this repository.

## Review focus

The inputs most likely to hurt a real user, and what should happen:

1. A row copied from another paper, which has no runs: it stays unlinked and is never accused.
2. The same model run twice, with the paper quoting the older run: linked to the run that matches.
3. A two-column "metric, value" table with nothing to cross-check: linked only when the value and the
   label agree on one place, and never auto-accused.
4. A results folder with a million logged values: finishes within a minute, or says what it skipped.
5. Round numbers such as 0, 1.0 or 100% that match everywhere: they add almost no confidence.

## Files

| File | Responsibility |
|---|---|
| `src/researchos/extract/numbers.py` | printed number and its rounding range |
| `src/researchos/ingest/latex.py` | tables as grids with source positions |
| `src/researchos/ingest/results.py` | results folder to leaves (value, file, place in file, attributes) |
| `src/researchos/link/addresses.py` | give every stored number an additive address, and add means over seeds ([decision](../adr/0001-link-whole-tables-with-additive-addresses.md)) |
| `src/researchos/link/labels.py` | how alike two labels are |
| `src/researchos/link/align.py` | find the pivot that explains a table |
| `src/researchos/link/confidence.py` | how unlikely a match is by accident |
| `src/researchos/cli.py` | `researchos link PAPER RESULTS` |
| `bench/labels.py`, `bench/real/*.toml` | hand-made answers for real projects |
| `bench/synthetic.py` | generated projects with planted errors |
| `bench/baselines.py`, `bench/score.py`, `bench/__main__.py` | comparisons and scores |

---

### Task 1: Printed numbers

- [x] `read_number(text) -> PrintedNumber | None`, `read_numbers(text) -> list[PrintedNumber]`,
  `PrintedNumber.accepts(true_value, scale) -> bool`. Tests: `tests/test_numbers.py`.

### Task 2: LaTeX tables

- [x] `read_paper(main, root) -> list[Table]`, `read_tables(text) -> list[Table]`.
  Tests: `tests/test_latex.py`, including hostile input and files outside the folder.

### Task 3: Results as one tree

**Produces:** `read_results(root: Path) -> Results`, where `Results.leaves: list[Leaf]`,
`Results.skipped: list[str]`, and `Leaf(value: float, file: str, pointer: str, attributes: dict[str, str])`.

- [ ] Failing tests, in `tests/test_results.py`:
  - `{"cifar10": {"ours": {"acc": 0.9}}}` gives one leaf, pointer `/cifar10/ours/acc`
  - text and settings beside a number become attributes: `{"model": "vit", "k": 5, "acc": 0.9}` gives
    the `acc` leaf `model=vit` and `k=5`
  - CSV, TSV and JSONL rows behave exactly like a JSON list of records
  - one file per run: folder and file names become attributes
  - `R0|30s` style keys split into parts when every sibling splits the same way
  - unreadable, huge and non-UTF-8 files are listed in `skipped`, and links out of the folder are not
    followed
- [ ] Implement, run, commit.

### Task 4: Hand-made answers for the development projects

**Produces:** `load_answers(path) -> Answers`, `Answers.expected(table, row, col) -> Expected`, where
`Expected` is a set of acceptable sources, or `none` (no run in the project), or `derived` (computed
from other cells).

- [ ] Failing test: a label file resolves to the leaves it names, and fails loudly when it names nothing.
- [ ] Label the five development projects by reading the paper, the result files and any table scripts.
- [ ] Check every label: the named leaves must give the printed value, or the cell is examined by hand.
- [ ] Commit.

### Task 5: Frames and seeds

**Consumes:** `Results`. **Produces:** (replaced by `Index(leaves, system)`, see decision 1) a `Frame` had
`attributes: dict[str, list[str]]`, `values: ndarray`, `sources: list[Source]`, where
`Source(how: "value"|"mean"|"median"|"max"|"min"|"last", leaves: tuple[int, ...])`.

- [ ] Failing tests: alike branches share a frame; unlike branches do not; rows that differ only by seed
  gain mean, median, max and min; attributes that always change together count as one.
- [ ] Implement, run, commit.

### Task 6: Alignment and confidence

**Consumes:** `Table`, `list[Index]`. **Produces:** `link_table(table, indexes) -> list[Link]`; for each
cell a `CellLink(source, scale, bits, status)` with status `supported`, `contradicted` or `unlinked`.

- [ ] Failing tests on small worlds built in the test: grid table; grid printed sideways; percentages
  stored as fractions; means over seeds; two-level headers; copied row stays unlinked; one wrong cell
  among good neighbours is contradicted; metric-list table links by value and label; round numbers alone
  do not create a link; the same input twice gives the same output.
- [ ] Implement: values propose candidates; pairs of cells in a row vote for the column attributes and
  pairs in a column for the row attributes; the best pivot is grown from the strongest matches; explained
  cells are removed and the rest tried again.
- [ ] Tune only on the development projects and generated ones. Commit.

### Task 7: Benchmark and command line

**Produces:** `uv run python -m bench run`, `uv run researchos link PAPER RESULTS`.

- [ ] Failing tests: scoring arithmetic on a hand-worked example; every planted error changes the printed
  value; the generator is reproducible from its seed.
- [ ] Generated projects with planted errors: typo, neighbouring row, best seed, wrong split, stale run,
  percent mix-up. Baselines: each number alone, and each number plus the closest label.
- [ ] Commit, then freeze the linker with a git tag.

### Task 8: Held-out projects

- [ ] Open held-out projects in the committed order. Skip one only if its tables hold no experiment
  results or its results are not in the repository, and record the reason.
- [ ] Label ten or more before running the linker on any of them. Commit the labels.
- [ ] Score once. Then review every disagreement by hand and report both numbers.
- [ ] Run an AI agent audit on up to ten of these papers with planted errors, and compare.

### Task 9: Learning chapters and report

- [ ] Chapters in `docs/learn/`: reading LaTeX; numbers and rounding; linking as pivot search; chance and
  confidence; evaluation. Each with maths, worked example, code walk-through, trade-offs, exercises and
  interview questions.
- [ ] `tests/test_docs.py` fails when a chapter names code that does not exist.
- [ ] Decision records in `docs/adr/`. Gate report in `docs/reports/phase-0.md`.
