# Test: do stored links beat an agent when results are rerun?

Written and committed before any agent ran. Results go to `docs/reports/`.

**Question.** Phase 0 showed that a Claude agent finds mistakes in a paper better than the linker. Is there still a
product in *keeping* the links, and re-checking them after every rerun?

## Papers

The next five projects in `bench/real/order.json`, after the five used for the Phase 0 agent comparison: `intelligraph`,
`contextcache`, `fusion`, `wheel`, `plasticity`. They are used as they come, not picked. My labels are the truth.

## Contestants

1. **Stored links.** One agent per paper reads the draft once and names the file and key behind each number. It sees a
   draft with planted mistakes. Code then checks each link and stores those that hold. After a rerun only code runs.
2. **One-off script.** One agent per paper is asked, once, for a script that checks the paper against its results. It
   gets the same draft. After a rerun only its script runs. This is what a researcher could do today, without us.
3. **Fresh audit.** A new agent reads the paper and the results after every rerun.

## Reruns

Three per paper. In each, some stored results change by 0.2% to 6%, along with their copies in other files, and the
paper (without planted mistakes) stays the same. A number is *stale* when it no longer matches its labelled source
after rounding. Small changes that rounding hides must not be reported.

## Measures

- share of labelled numbers that get a stored link
- planted mistakes caught when the links are first checked
- stale numbers caught, and false alarms on labelled numbers that still hold
- tokens and time per rerun

Reports about cells without a label are listed and read by hand, and are not counted as false alarms unless wrong.

## What each outcome means, decided now

| Outcome | Decision |
|---|---|
| Links cover at least 90% of the labelled numbers, catch at least 95% of the stale ones, raise at most 1 false alarm per 5 reruns, **and** beat both others on caught or on false alarms without losing on the other | Build it around stored links |
| Links reach those targets, but the script or the fresh audit is as accurate | Don't build it in this form. What remains is convenience and cost, and I say so |
| Links miss the targets | Stop, and explain why |

"Beat" means a difference of at least 5 percentage points in stale numbers caught, or at least 1 false alarm per 5
reruns. Smaller differences count as equal, since this test is too small to see them.
