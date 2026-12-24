# 5. Measuring whether it works

**Problem.** Know how good the linker is on papers it has never seen, without fooling ourselves.

## Intuition

A method that is tuned on ten papers will look good on those ten papers. Only papers that played no part in the
design say how it will do for a new user. So the order of the projects was drawn at random and committed before
the linker existed. Five projects were used for development. The others stayed closed until the linker was
frozen under a git tag, and were labelled before it was run on them.

## The measures

- **Precision** of links: of the links it shows, how many are right?
- **Recall** of links: of the numbers whose source exists, how many did it link?
- **Errors caught**: we plant mistakes in tables that are known to be right and count how many it reports.
- **False accusations** per paper, on the original papers.

Precision and recall pull against each other. A tool that only speaks when it is certain has high precision and
low recall.

## How sure are the numbers themselves?

A percentage from a small sample is uncertain. The Wilson interval for `k` successes in `n` trials, with
`p = k/n` and `z = 1.96`, is

    (p + z²/2n ± z·√(p(1−p)/n + z²/4n²)) / (1 + z²/n)

*Worked example.* The linker caught 227 of 267 mistakes in linked rows, 85.0%. The formula gives 80.2% to
88.8%. The target of 90% lies outside, so this is a real miss and not bad luck.

Zero needs its own rule. With no false accusation in 11 papers, the true rate can still be up to about
`3/11 = 0.27` per paper (the *rule of three*). "We saw none" does not mean "there are none".

Both calculations treat cases as independent. Numbers from the same paper are not, so the real
uncertainty is larger.

## In the code

- [`draw_order`](../../bench/projects.py) fixes the random order.
- [`load`](../../bench/labels.py) and [`check`](../../bench/labels.py) read the hand-made labels and make sure
  that every labelled source really holds the printed number.
- [`plant`](../../bench/plant.py) makes the mistakes: typos, neighbouring cells, swaps and drifted results.
- [`alone`](../../bench/baselines.py) and [`labelled`](../../bench/baselines.py) are the simple baselines.
- [`score`](../../bench/score.py) puts it together.

## The baseline that changed the decision

Phase 0 compared the linker with an agent that audits a paper. The [rerun test](../reports/2026-12-24-rerun-test.md) added
the strongest rival we could think of: the same agent, asked once for a script. It did as well as our stored links, and
found stale numbers in cells that our links did not cover.

Two habits made that visible. The **rules came first**: which result leads to which decision was committed before any
agent ran, so a disappointing result could not be explained away. And the **measuring tool was tested on a known answer**:
[`score`](../../bench/rerun.py) was first given perfect links. It reported five false alarms, which led to a bug in
[`confirm`](../../bench/rerun.py) and not in the links.

When every contestant scores 100%, the test has hit a *ceiling*: it can't rank them any more. It can still answer "is ours
clearly better?", and here the answer was no.

## Trade-offs

Planted mistakes are easy to count, but only as realistic as our idea of how people go wrong. The labels are
ours too: when the linker disagreed with them, it was often right, and the labels had missed a source. The
report gives both figures, before and after that review, because reviewing only the disagreements favours the
linker.

## Exercises

1. Compute the Wilson interval for 19 of 28 caught mistakes. Would you claim to beat a tool that caught 17?
2. Why must the labels be committed *before* the linker runs on a paper?
3. Name a kind of real mistake that `plant` does not make.

## Interview questions

- *What is data leakage?* Information from the test set reaching the design, for instance by looking at the
  test papers to decide on a threshold.
- *Why report baselines?* 74% of mistakes caught means little until you know that searching for each number
  alone caught 25% and accused seven right numbers per paper.
- *Why is a held-out set used up?* Once you change the method because of its results, it has become
  development data. The next version needs new papers.
