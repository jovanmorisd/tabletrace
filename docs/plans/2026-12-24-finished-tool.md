# Design: a small finished tool

24 December 2026. Approved in conversation.

**Goal.** Turn the tested linker into something a stranger can use and a recruiter can look at: one command, one report,
one demo page. Both tests said not to build the bigger product, so this is the end state and not a first step.

**Not included:** accounts, payments, a database, a server, an AI model, PDF input, citation or significance checks.
The tool runs on the user's own machine, so there is nothing to log in to, and unpublished papers stay private.

## The command

    researchos check PAPER RESULTS [--report FILE]

`PAPER` is a `.tex` file or a folder that holds one paper. `RESULTS` is a folder of JSON, JSONL, CSV or TSV files. It prints
the problems with file and line, and writes one HTML page.

| Exit code | Meaning |
|---|---|
| 0 | nothing contradicts the results |
| 1 | at least one number doesn't match |
| 2 | the paper or the results could not be read |

## What it says about a number

| Status | When | Mark in the report |
|---|---|---|
| Matches | linked with confidence, and equal after rounding | thin blue line |
| Doesn't match | its row and column are established without it, and the stored value differs | red ring |
| Rounding | off by one in the last printed digit, with the evidence of "doesn't match" | dotted red line |
| Unsure | a likely source, with too little evidence to say more | dashed grey line |
| Not found | no stored number explains it | no mark, grey text |

The rules in `link/confidence.py` decide this. One fix was made in `link/align.py`: the number a search starts from no longer
counts as certain. The scores on all 21 labelled papers were the same before and after, so they still describe the tool.

## The report

- One file, no requests to anywhere. It can be mailed to a co-author and opened offline.
- The paper's tables on a white page. Selecting a number shows its evidence in the margin: the printed value, the stored
  value, the file and key, and for an average, each run as a dot on a line.
- If a wrong average equals one of its runs, it says so ("this is the best single run").
- Text from the paper and the results is untrusted. It is escaped, and a content security policy allows only our own script.
- Status is shown by shape as well as colour. It works by keyboard and on a phone.

## The demo

`examples/demo/` holds an invented paper and invented results with four planted problems. `docs/index.html` explains the tool
and shows the real report for that paper. A test fails if the published report differs from what the code produces.

## Approaches considered

1. **One generated HTML file (chosen).** No server, no build step, private by design.
2. A local web server with a React page. Nicer interactions, but another language, a build and a running process.
3. Terminal output only. Smallest, but a table with marks is far easier to judge than a list.
