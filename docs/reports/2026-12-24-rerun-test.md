# Rerun test: are stored links worth a product?

24 December 2026. The [rules](../plans/2026-12-24-rerun-test.md) were committed before any agent ran.

**Result: not in this form.** Stored links worked perfectly on the simulated reruns. So did a script that an agent wrote
once, and so did a fresh agent each time. The rules say what follows: don't build the product around stored links.

## Results

Five papers from public projects, three simulated reruns each, 97 stale numbers.

| | Stored links | One-off script | Fresh audit |
|---|---|---|---|
| Stale numbers caught | 97 of 97 | 97 of 97 | 97 of 97 |
| False alarms | 0 | 0 | 0 |
| Stale *derived* numbers also found | 0 of 16 | 16 of 16 | 16 of 16 |
| Planted mistakes caught in the draft | 39 of 40 | 40 of 40 | not tested |
| Setup per paper, once | about 92,000 tokens | about 113,000 tokens | none |
| Cost per rerun | 0.3 seconds | 0.2 seconds | about 94,000 tokens |

Derived numbers are differences and convergence orders in one table, which are computed from stored results but not
stored themselves. They have no label, so I recomputed all 16 separately: each one was out of date.

The proposed links covered 461 of the 466 labelled numbers (98.9%). The one mistake they missed sits in a cell with too few
neighbours for the code to accuse it.

## Against the rules

| Rule | Result |
|---|---|
| Links cover at least 90% of labelled numbers | met, 98.9% |
| Links catch at least 95% of stale numbers | met, 100% |
| At most 1 false alarm per 5 reruns | met, 0 in 15 |
| Better than both others | **missed**: equal on stale numbers and false alarms, and worse on derived ones |

## What it means

The hard part, working out which experiment a number came from, is no longer hard for an agent. Whatever it finds out, it can
write down as a script as easily as we can store it as links. One prompt and a few minutes replace the core of the
planned product, for people who use such an agent.

One thing stood out. In 8 of the 15 audits, the agent also said that summaries no longer agreed with the raw data beneath
them, and in 3 more that a stored value was impossible or didn't fit its own parts. The links don't look for that, and the
scripts didn't report it. The simulation caused it, because it changed summaries and left the raw
data alone. The same thing happens in real projects when a summary isn't regenerated.

## What this test can't tell

- Five small, tidy projects with 8 to 195 result files. Large or messy ones may differ.
- Only values changed. Nobody added a column, reordered rows or renamed a file, which could break scripts and links alike.
- Every contestant scored 100%, so the test was too easy to rank them. It shows that links are not clearly better. It does
  not show that the three are equal everywhere.
- The truth is my own labelling, and one agent model was used.
- Seven of the 15 audits were cut off by a network failure and continued from where they stopped.
- A sanity check with perfect links, run before the agents, exposed a bug in how units were chosen. It was fixed before any
  agent started.

## Reproduce

    uv run python -m bench.rerun prepare LABELS... --to FOLDER
    uv run python -m bench.rerun score LABELS... --to FOLDER

The tasks, proposed links, answers and scores are in `bench/real/rerun/`.
