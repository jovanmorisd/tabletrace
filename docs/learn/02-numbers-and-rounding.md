# 2. Printed numbers and rounding

**Problem.** The paper says 84.3 and the file says 0.84273. Do they agree?

## Intuition

A printed number is not a point, but an interval: every true value that would have been printed that way.
"84.3" stands for everything from 84.25 to 84.35. Comparing means asking whether the stored value, after a
change of unit, falls in that interval.

## The maths

With `d` digits after the point, half a unit in the last place is `h = 0.5 · 10^-d`. A stored value `x`
printed at scale `s` agrees with the printed value `v` when `|s·x − v| ≤ h`.

*Worked example.* `v = 84.3`, `d = 1`, `h = 0.05`, `x = 0.84273`, `s = 100`. Then `|84.273 − 84.3| = 0.027`,
which is at most 0.05, so they agree. For `x = 0.8436` the distance is 0.06: they don't.

Two details matter:

- **Ties.** 0.125 becomes 0.13 in one program and 0.12 in another, which rounds half to even. We accept both.
- **Binary fractions.** A computer stores 0.1 as slightly more than 0.1. A strict `<=` would fail at the edge
  for no visible reason, so there is a slack of a millionth of `h`.

Large rounded numbers have a negative `d`: "1.5M" is known to the nearest 100,000, so `d = −5`.

## In the code

- [`PrintedNumber`](../../src/researchos/extract/numbers.py) keeps value, decimals, position, and any spread
  ("± 0.2") or interval beside it. Its `half_unit` and `accepts` are the two formulas above.
- [`read_numbers`](../../src/researchos/extract/numbers.py) finds the numbers in a cell.
- [`SCALES`](../../src/researchos/link/addresses.py) lists the unit changes we try, each with a cost.
- [`verdict`](../../src/researchos/link/confidence.py) calls a difference of one last-place unit "rounding",
  because it usually comes from cutting digits off or rounding twice.

## Trade-offs

Accepting more scales finds more true links and more accidents. Each scale is therefore paid for with
evidence (chapter 4). `10^-3` on its own is still read as 10, a known gap that the held-out papers revealed.

## Exercises

1. Which stored values does "0.10" accept that "0.1" also accepts? Which does only one of them accept?
2. A value was rounded to 84.25 and then to 84.3. The truth was 84.246. What is the verdict?
3. Write a property test: for any `x` and `d`, `read_number(f"{x:.{d}f}").accepts(x)` is true.

## Interview questions

- *Why not compare with `abs(a − b) < 1e-6`?* The right tolerance depends on how many digits were printed.
  A fixed one is too strict for "84" and too loose for "0.0000004".
- *What is round half to even for?* Always rounding .5 up adds a small bias to sums. Rounding to the even
  neighbour cancels it on average.
