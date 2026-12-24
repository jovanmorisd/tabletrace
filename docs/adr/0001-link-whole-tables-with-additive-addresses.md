# 1. Link whole tables, using addresses that add up

Date: 2026-12-23. Status: accepted.

## Problem

One printed number says little: "81.9" matches many stored numbers by accident. A table says a lot,
because its rows and columns each stand for a setting that stays the same along the whole line.

The first plan turned the results into data frames and tried to match table rows to frame rows. That
needs to know in advance which level of a JSON file is a row, which is a column and which is a repeat.
Real projects nest these in every possible way.

## Decision

Every stored number gets an *address*: the set of (level, value) pairs that leads to it, such as
{method: vit, dataset: svhn, metric: acc}. Each pair is hashed to 64 bits, and the address is the sum
of its hashes. Changing one setting then adds the same amount to the address wherever it happens, so

    address(row, column) = base + row offset + column offset

holds for any nesting. Finding the experiment behind a table becomes finding one offset per line.
The search votes for offsets that explain several cells, grows a block one line at a time, and scores
it in bits: evidence from matching cells and labels, minus the cost of the choices made.

Code: `src/tabletrace/link/addresses.py`, `align.py`, `words.py`, `confidence.py`.

## Consequences

- One method covers tables in either direction, nested JSON, folders per run, CSV files, percent and
  unit changes, and means over seeds.
- The answer is one match or none. The author is asked when the evidence is thin.
- A mistake is only reported when its row and its column are each established by other numbers. Tables
  with one number per row therefore get links, but their mistakes are rarely caught without help.
- Rows that combine two different experiments need two blocks, which costs evidence.

## Alternatives

- Matching each number alone: simple, but with false accusations by the dozen (see the benchmark).
- A language model that reads the repository: kept as a baseline, because its answers can change between
  runs and cannot be checked by themselves.
- Macros written by the author: exact links, but more work for every author. This is the fallback if
  automatic linking misses its targets.

## What the measurements said

Later the same day, a Claude agent caught 28 of 28 planted mistakes in five held-out papers, where this linker
caught 19, both without a false accusation. See the [report](../reports/phase-0.md). The linker is still useful for
the links it is sure of, but it should not be the only source of links.
