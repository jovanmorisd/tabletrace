# 6. From links to a report people can trust

**Problem.** The linker returns scores. An author needs to know which number to look at, why, and where. The report is also
built from other people's text, which may be hostile.

## Intuition

Say only what the evidence supports, and show it. Every status is a different claim, so each has its own rule and its own mark.
A page that shows untrusted text must treat all of it as text, never as HTML.

## From score to status

| Status | Rule |
|---|---|
| Matches | the values agree after rounding, with at least 4 bits of support |
| Doesn't match | they differ, and the row and column have 4 bits of evidence *without* this number |
| Rounding | they differ by one in the last digit, with the same evidence |
| Unsure | there is a candidate, but less evidence |
| Not found | no candidate at all |

*Worked example.* The sample paper prints 83.3. The five runs are 82.79, 82.76, 82.05, 83.30 and 83.07. Their mean is
`413.98 / 5 = 82.80`, which prints as 82.8. So the number is wrong. It also equals the largest run after rounding, so the
report names the likely cause: the best run was printed instead of the mean.

## A mistake the sample paper exposed

One row of the sample is copied from "another paper", so nothing in it has a source. The first version called one of
its numbers a match, with 19 bits. The search starts from one number and compares every other row and column with its
rivals, but the starting number had no rivals and was treated as certain. Its evidence is now capped by the best of the
others, which was 2.6 bits, so it became "unsure". The benchmark scores didn't change. The lesson: a benchmark only finds the
kinds of mistakes it contains, and mine had no copied rows.

## Untrusted text

A caption may contain `<img src=x onerror=...>`. If it reached the page as HTML, opening the report would run it. There are two
defences:

1. Everything from the paper or the results goes through `html.escape`, which turns `<` into `&lt;`.
2. The page carries a *content security policy*. It forbids all network requests, and allows a script only when its SHA-256
   hash equals the one in the policy. Even a missed escape could not run foreign code.

The terminal has the same problem on a smaller scale: control characters in a file name can move the cursor or recolour
text, so the command removes characters that can't be printed.

## In the code

- [`check`](../../src/researchos/check.py) reads both sides, links every table and collects a
  [`Finding`](../../src/researchos/check.py) for each number.
- [`find_paper`](../../src/researchos/check.py) picks the main file, and asks when there are several.
- [`render`](../../src/researchos/report.py) builds the page and the policy.
- [`main`](../../src/researchos/cli.py) is the command, and [`summary`](../../src/researchos/cli.py) is what it prints.

## Trade-offs

- One HTML file instead of a web app: private, nothing to host, can be mailed. But several people can't comment on it together.
- Plain f-strings instead of a template library: one dependency less. But nothing escapes by default, so
  [a hostile paper](../../tests/test_check.py) is part of the tests.
- The exit code is 1 for a wrong number and not for "unsure". Otherwise a build would fail for things nobody can act on.

## Exercises

1. Remove one `escape` call in `report.py` and run the tests. Which one notices?
2. Add a method with three seeds to `examples/demo/results/accuracy.csv` and a row for it in the paper. Print its median instead
   of its mean. What does the tool say, and is that right?
3. Why does the rounding status need evidence too, although it sounds harmless?

## Interview questions

- *Why escape if you have a content security policy?* Either could have a gap. The policy also wouldn't stop fake text or a
  fake link.
- *Why is a hash better than allowing inline scripts?* `unsafe-inline` allows an attacker's script as well. The hash allows
  exactly one.
- *Why isn't "not found" an error?* Numbers copied from other papers and settings such as "32 channels" have no source in the
  results. Calling them wrong would bury the real mistakes.
