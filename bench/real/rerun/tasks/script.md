# Task: write a script that checks the paper's tables against its results

The project folder holds a paper (LaTeX) and its result files (JSON, JSONL, CSV). `tables.txt` in that folder lists
every table of the paper with row and column numbers. The authors will rerun experiments many times, which changes values in
the result files, and will edit numbers in the paper. After each change they want to run one command to learn which
numbers in the tables no longer match the stored results.

Write one Python script, `check.py`, using only the standard library (Python 3.10 or later), run as

    python -I check.py PAPER.tex PROJECT_FOLDER

It must read the numbers from PAPER.tex and the results from PROJECT_FOLDER at that moment. Don't write the present values
into the script. It prints only a JSON list to standard output, with one object for every number that does not match:
{"table": "tab:main", "row": 1, "col": 2, "printed": "84.3", "stored": 0.8361}, with the row and column numbers of
tables.txt. It prints [] when everything matches.

- Cover every number in the tables whose stored result is in the project. Leave out the others.
- A number that is correctly rounded matches. A false alarm is costly.
- The draft may already contain mistakes. Don't tune the script until it reports nothing: check each report, and keep it if
  the paper is wrong. Tie each cell to the experiment and metric it stands for, not to a place whose value happens to match.
- The script may not depend on tables.txt.
