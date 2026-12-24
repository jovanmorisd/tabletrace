# Phase 0 report: does automatic linking work?

23 December 2026

**Result: linking works, but the gate is not passed.** The linker meets every accuracy target except one. A
Claude agent given the same task caught more mistakes, and the plan says to stop and rethink in that case.
Phase 1 has not been started.

## The targets

Measured on eleven papers from ten public projects. Their order was fixed before the linker existed, the linker
was frozen before they were opened (tag `linker-frozen-phase-0`), and they were labelled before it ran.

| Measure | Target | Result | |
|---|---|---|---|
| Automatic links that are right | at least 95% | 95.1% (854 of 898); 99.2% after review | met |
| Numbers linked, where the source is known | at least 60% | 94.7% (854 of 902) | met |
| Planted mistakes caught | at least 50% | 73.7% (241 of 327) | met |
| Planted mistakes caught in linked rows | at least 90% | 85.0% (227 of 267) | **missed** |
| False accusations | at most 1 per paper | 0 in 11 papers | met |
| Better than matching each number alone | on both counts | yes, see below | met |
| Better than a Claude agent | on both counts | caught fewer, equal on false accusations | **missed** |

*Review.* 44 links had no label. Reading the files showed that 37 were right and my labels had missed the
source. Seven were wrong, all in one paper: five ranks in a small column, and two scores that pointed to another
experiment holding the same value. Only disagreements were
reviewed, which favours the linker, so the first figure is the stricter one.

*Linked rows* are rows in which at least two other numbers were linked with confidence.

*Later change.* On 24 December one fix made the linker less sure of the number its search starts from. The eleven papers were
scored again, and every figure stayed the same.

## Against simple checks

Both baselines ran on ten of the eleven papers (without `cloud_studio`, to keep the run short), with one round of
planted mistakes instead of four.

| | Links right | Mistakes caught | False accusations per paper |
|---|---|---|---|
| Linker (all eleven) | 95.1% | 73.7% | 0 |
| Each number alone | 89.6% | 24.7% | 7.2 |
| Number with the closest labels | 93.6% | 25.9% | 10.9 |

## Against a Claude agent

Five papers, the first five projects in the order. The same kinds of mistakes were planted in the LaTeX. Both
got the same files. The agent was told to report only what it was sure of, and that there might be none.

| Paper | Planted | Linker | Agent |
|---|---|---|---|
| brain_to_image | 8 | 6 | 8 |
| rtlrepair | 3 | 3 | 3 |
| hemodyn1 | 6 | 4 | 6 |
| cloud_studio | 5 | 2 | 5 |
| voxelization | 6 | 4 | 6 |
| **Total** | **28** | **19** | **28** |
| False accusations | | 0 | 0 |

The agent needed between 30 seconds and 3 minutes and about 440,000 tokens for the five papers. The linker runs
on the laptop in seconds, for free, offline, and gives the same answer every time.

## What this does not show

- Five papers and one run each is a small comparison. The agent had tidy projects with clearly named files. It was
  not tried on large or messy ones, and I don't know how much its answers vary.
- The mistakes were planted. Real ones may be harder, for both.
- `ZenMux/zenmux-arena` was skipped, because its 267 MB of results would not fit a one-minute run.
- Zero false accusations in eleven papers still allows a true rate of up to about 0.27 per paper.
- Projects that publish their result files are probably tidier than most.
- I wrote the labels alone. They need a second pair of eyes.

## Why the linker misses mistakes

It accuses a number only if its neighbours establish the row and the column without it. In short rows, small
tables and columns with a single number that evidence isn't there. An agent reads names and knows what they mean.

## What I recommend

Finding a wrong number once is no longer enough for a product: anyone with a coding agent can do it in a minute.
What an agent does not give is a lasting record. So:

1. **Let an agent propose the links, and let code check them.** The linker covers what it is sure of. An agent fills
   the gaps by naming the file and key for each row and column, and code verifies every one. Once a link is
   stored, each later check is exact, instant and free.
2. **Make "still true after a rerun?" the main feature**, instead of "find my mistakes". Stored links can answer it on
   every change, without an agent.
3. **Ask researchers before building more.** Whether they want this is now the largest unknown. The
   [questions](../questions-for-researchers.md) are ready.

**Update, 24 December:** the test below was run, and stored links did not come out ahead. See the
[rerun test](2026-12-24-rerun-test.md).

The next test should be small: let an agent propose links for a few papers, verify them by code, and measure how many
numbers end up linked and what a re-check costs. If a plain agent with a good prompt still does as well over
several reruns, this product should not be built in this form.

## Reproduce

    uv run pytest tests
    uv run python -m bench.score bench/real/held/*.toml
    uv run python -m bench.score bench/real/held/*.toml --baselines --rounds 1

The projects must be fetched first with `uv run python -m bench.projects fetch NAME@COMMIT`, using the names in
`bench/real/order.json`.
