# Talking about this project

Short answers to the questions an interviewer is likely to ask. Learn the reasoning, then say it in your own words. Each
[chapter](learn/README.md) has more detailed questions about its own topic.

**What does it do?**
It checks the numbers in a paper's tables against the experiment files. It finds out by itself which stored result each number
came from, then compares them after rounding.

**What was hard?**
Finding the right source. A number like 82.8 matches many stored values by accident. The trick is to link the whole table at
once, because every row must make the same step from one column to the next.

**How does the search work?**
Each (level, value) pair, such as dataset=svhn, gets a fixed random 64-bit number. An address is the sum of its pairs. Going
from one dataset to another then changes every address by the same difference, and equal differences are found by sorting
instead of trying out all combinations. See [chapter 3](learn/03-linking-as-address-search.md).

**How does it decide that a number is wrong?**
It counts evidence in bits, which are logarithms of likelihood ratios. It accuses a number only if the rest of its row and column
settle where it belongs. See [chapter 4](learn/04-evidence-in-bits.md).

**How do you know it works?**
Eleven papers were kept aside. The code was frozen before they were opened, and they were labelled before it ran. 95.1% of the links were
right, it caught 73.7% of planted mistakes, and it accused no correct number. See [chapter 5](learn/05-evaluation.md).

**Wouldn't ChatGPT or Claude do this better?**
At finding mistakes, yes. On five papers a Claude agent caught 28 of 28 and this tool 19. That was measured, and it changed the
plan: I had a larger product in mind and chose a small tool instead. The tool is instant, free, private and
repeatable, which suits a check on every change.

**What would you improve?**
Small tables, where most misses are. A person confirming one row would give the evidence that is missing. Claude wrote the labels of the
test papers, so I'd also have more of them checked by people.

**Tell me about a bug.**
The sample paper has a row copied from another paper, and the tool called one of its numbers a match. The search trusted its
starting point without checking it. The benchmark had missed it because it held no such rows. See
[chapter 6](learn/06-command-and-report.md).

**Why no AI model, server or login?**
Unpublished papers are private, and the answer must be the same every time. Everything runs on the author's computer, so
there is nothing to log in to.

**Did you use AI to build it?**
Yes. It was built with Claude Code. Be ready to say what you decided, what you checked yourself, and to explain any file you
are shown.

## A line for the resume

> Built an open-source Python tool that links numbers in LaTeX tables to experiment results. On 11 unseen papers, 95% of its links
> were correct, and it caught 74% of planted errors with no false accusations, against 26% for the best simple baseline.

Before using it: read the six chapters, and check about 50 of the labels in `bench/real/held/` yourself.
