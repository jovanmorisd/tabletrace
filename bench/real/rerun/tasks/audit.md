# Task: find the numbers in the paper that no longer match the results

The project folder holds a paper (LaTeX) and its result files (JSON, JSONL, CSV). Some experiments were just rerun,
so some stored results have changed since the tables were written. `tables.txt` in that folder lists every table of the
paper with row and column numbers.

Find every number in the paper's tables that does not match the stored result it stands for. There may be none or many.
A number that still matches after correct rounding is fine, even if the stored value moved a little. Report only what
you are confident about, since a false alarm is costly. The result files are the truth; prose and notes may be old.

Write a JSON list, one object per wrong number, with the row and column numbers of tables.txt:
[{"table": "tab:main", "row": 1, "col": 2, "printed": "84.3", "stored": 0.8361}]
Write [] if everything matches.
