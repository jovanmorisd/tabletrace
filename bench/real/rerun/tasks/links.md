# Task: say where each number in the paper's tables comes from

The project folder holds a paper (LaTeX) and its result files (JSON, JSONL, CSV). `tables.txt` in that folder lists
every table of the paper with row and column numbers. For every number in the tables whose stored result is in the
project, name the file and the place in it. Work from meaning: which experiment is this row, which metric is this column?

The draft may contain mistakes. When a printed number disagrees with the stored result that its row and column stand
for, still name that result. Never pick another place just because its value happens to match.

Leave out numbers that have no stored result (settings, numbers from other papers, differences that aren't stored).

Write one TOML file with blocks like these:

    [[link]]
    table = "tab:main"
    source = "results/summary.json#/runs/{row}/metrics/{col}"
    rows = { 1 = "0", 2 = "3" }          # table row number = "text put in place of {row}"
    cols = { 2 = "acc", 3 = "f1", "3.1" = "f1_std" }   # table column number = "text put in place of {col}"

    [[link]]
    table = "tab:other"
    source = "results/other.csv#/{cell}"
    cells = { "1,2" = "0/acc", "4,2" = "7/loss" }      # "row,column" = "text put in place of {cell}"

- `source` is file#pointer. The file is relative to the project folder. The pointer is a JSON pointer.
- In a CSV file the pointer is /ROW/COLUMN NAME, where the first row after the header is 0. JSONL: /LINE/key, from 0.
- {row}, {col} and {cell} may stand anywhere in `source`, also in the file name, and their text may contain slashes.
- Row and column numbers are those of tables.txt. Row 0 is the first line there.
- When a cell holds several numbers, "3" is the first, "3.1" the second. A number after ± is "3±".
- Name each number once. Quote keys that contain a dot, a comma or ±. The file must be valid TOML.
- Use as many blocks as you need.
