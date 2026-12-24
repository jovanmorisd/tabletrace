# 4. Evidence measured in bits

**Problem.** Decide when a link is certain enough to show, and when a mismatch is certain enough to call it a
mistake. A false accusation costs more trust than a missed error.

## Intuition

Every matching cell makes a link more likely, and every free choice we made on the way makes it less
impressive. Measured in bits, both can simply be added and subtracted. Ten bits mean "1,024 times likelier".

## The maths

For one cell, compare two explanations: the link is right, or it is an accident. Let `q` be the chance of an
accidental match and `ε = 0.03` the share of printed numbers that are wrong. Bayes' rule says to multiply the
odds by the likelihood ratio, so in bits we add

- `log2((1 − ε) / q)` for a match
- `log2(ε / (1 − q))` for a mismatch.

*Worked example.* With `q = 1/490`, a match is worth `log2(0.97 · 490) = 8.9` bits, and a mismatch costs
5.1 bits. In a row of five cells with four matches and one mismatch the sum is `4 · 8.9 − 5.1 = 30.5` bits, so
the row is still beyond doubt, and the fifth number is what is wrong.

Choices are paid for in the same currency. Picking one of `k` possible offsets costs `log2(k)` bits. That is the
idea of *minimum description length*: a good explanation is one that is shorter than the data it explains.

A link's `support` is the evidence for its row or its column, whichever is weaker, and never more than the lead
over the next best different answer. The number the search starts from has no rivals, so its lead is that of the
best other row or column. `others` is the same without the number itself. It answers the question
that matters for an accusation: how sure would we be of this place if this number were not there?

## In the code

- The constants at the top of [`link_table`](../../src/tabletrace/link/align.py)'s module, such as
  [`ERROR_RATE`](../../src/tabletrace/link/align.py), [`LABEL_BITS`](../../src/tabletrace/link/align.py) and
  [`ENOUGH_TO_ACCUSE`](../../src/tabletrace/link/align.py).
- [`verdict`](../../src/tabletrace/link/confidence.py): supported, contradicted, rounding or unsure.

## Trade-offs

Adding bits assumes the cells are independent. They are not quite: results in one row resemble each other.
The caps, such as [`LEAST_CHANCE`](../../src/tabletrace/link/align.py), keep one lucky number from deciding
alone. The threshold of 4 bits was chosen on the development papers and then frozen.

A two-column table can be linked, but its mistakes can't be proven: take one number away, and too little
remains. There the author is asked.

## Exercises

1. How many bits is a match worth when `q = 0.5`? What does that say about columns of small whole numbers?
2. With 4 matches worth 3 bits each and one mismatch, is the row still above 4 bits?
3. Set `ENOUGH_TO_ACCUSE` to 1 and run `bench.score` on the development papers. What changes?

## Interview questions

- *Why logarithms?* Products of many small probabilities underflow. Sums of logarithms don't, and they are
  easier to read.
- *Is 4 bits a probability of 94%?* Only if both explanations were equally likely beforehand. It is a score
  that must be calibrated on data.
- *How do you choose the threshold?* From the cost of each kind of error. Here a false accusation is the
  expensive one.
