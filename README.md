# TableTrace

Finds the numbers in a LaTeX paper that don't match the experiment results behind them.

[![Cover of the launch video: the table as a white model, with 83.3 in red above its block, and the words Find the number that doesn't fit](docs/launch.jpg)](https://jovanmorisd.github.io/tabletrace/launch.mp4)

[Watch the 23-second video](https://jovanmorisd.github.io/tabletrace/launch.mp4), with sound.

You rerun an experiment, and one old number stays in Table 2. This tool reads the paper and the result files, works out
which experiment each number came from, and marks the ones that don't agree. It runs on your own computer, uses no AI model,
and sends nothing anywhere.

    $ tabletrace check examples/demo/paper examples/demo/results
    main.tex:22  Sparrow (ours), CIFAR-100
        The paper prints 83.3. The results give 82.8 (mean of 5 values). 83.3 is the highest single run.
    ...
    51 numbers in 3 tables: 3 don't match, 1 rounding, 3 unsure, 1 not found, 43 match

It also writes a report that shows the paper's tables with every number marked. Select one to see the file, the key and the
single runs behind it. [Try the live demo](https://jovanmorisd.github.io/tabletrace/).

[![The demo page: a table built as a white model. Solid numbers stand on blocks for the stored results, and 83.3 floats above its block in red](docs/demo.jpg)](https://jovanmorisd.github.io/tabletrace/)

## Use it

You need Python 3.13 and [uv](https://docs.astral.sh/uv/).

    git clone https://github.com/jovanmorisd/tabletrace
    cd tabletrace
    uv run tabletrace check PAPER RESULTS --report report.html

`PAPER` is a `.tex` file or the folder it is in. `RESULTS` is a folder of JSON, JSONL, CSV or TSV files. The exit code is 1
when a number doesn't match, so it can guard a build, and 2 when the paper or the results can't be read.

## How it works

A single number matches something by accident all the time. A whole table rarely does. Each stored number gets an address
that can be added and subtracted, so that moving one column to the right in the table is the same step in every row. The
search looks for the steps that explain the most cells, and counts the evidence in bits. A number is called wrong only when
the other numbers in its row and column settle where it belongs.

The [learning chapters](docs/learn/README.md) explain each part with its maths, a worked example and the code.

## How well it works

Measured on eleven papers from ten public projects that were not used during development, with mistakes planted in copies of
their tables. The simple check looks up each number on its own.

| | This tool | Simple check |
|---|---|---|
| Links to the right experiment | 95.1% | 89.6% |
| Planted mistakes caught | 73.7% | 24.7% |
| Correct numbers called wrong, per paper | 0 | 7.2 |

**An AI agent finds more.** On five of the papers, a Claude agent caught all 28 planted mistakes, and this tool caught 19.
Neither accused a correct number. A second test asked whether keeping the links pays off when results are rerun, and a script
that an agent wrote once did just as well. That is why this is a small free tool and not a larger product. What it offers
over an agent: it takes seconds, costs nothing, works offline and gives the same answer every time.

Reports: [linking and baselines](docs/reports/phase-0.md), [rerun test](docs/reports/2026-12-24-rerun-test.md).

## Limits

- It checks numbers in tables, not in sentences or figures, and reads LaTeX only.
- It misses about one planted mistake in four, mostly in small tables where little surrounds the number.
- A number copied from another paper can match a stored result by accident.
- `10^-3` written on its own is read as 10.
- Result files over 64 MB are skipped, and the report lists them.
- Claude wrote the benchmark's labels, and nobody has checked them yet. Treat the accuracy figures with that in mind.

## Development

    uv run pytest
    uv run ruff check .
    uv run mypy
    uv run python -m bench.score bench/real/dev/*.toml   # needs the projects, see docs/reports/phase-0.md

After a change to the report, write the published sample again, or a test fails:

    uv run tabletrace check examples/demo/paper examples/demo/results --report docs/sample-report.html

Developed by [Jovan Moris D](https://github.com/jovanmorisd). Licence: Apache-2.0. The demo page includes [Three.js](docs/vendor/LICENSE-three.txt) (MIT) and the fonts
[Jost](docs/fonts/OFL-jost.txt), also used for the 3D digits, and [Instrument Sans](docs/fonts/OFL-instrument-sans.txt) (OFL 1.1).
