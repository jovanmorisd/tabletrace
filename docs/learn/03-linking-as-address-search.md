# 3. Finding the experiment behind a table

**Problem.** Given a table and thousands of stored numbers, find where each printed number came from. No
file says which run belongs to which row.

## Intuition

Take one number, 81.9. With one decimal between 50 and 99 there are 490 possible printed values. Among 500
stored numbers spread over that range, the chance that at least one matches by accident is
`1 − (1 − 1/490)^500 ≈ 64%`. One number proves nothing.

A table has structure, though. Going from the "SVHN" column to the "CIFAR" column means the same change in
every row. If one change explains twenty cells at once, that is no accident.

## The idea: addresses that add up

Each stored number is described by a set of (level, value) pairs. Give each pair a random 64-bit number and
let the address be their sum modulo 2^64.

*Worked example*, with small numbers: resnet = 17, vit = 42, svhn = 5, cifar = 90, acc = 3.

| | svhn | cifar | difference |
|---|---|---|---|
| resnet | 17+5+3 = 25 | 17+90+3 = 110 | 85 |
| vit | 42+5+3 = 50 | 42+90+3 = 135 | 85 |

The difference between the columns is `90 − 5 = 85` in every row, however the file is nested. So a table is
`address(row, column) = base + row offset + column offset`, and linking means finding those offsets.

Two different sets could get the same sum. With `n` addresses the expected number of such pairs is about
`n² / 2^65`: for a million addresses, 0.00000003. We ignore it.

This trick is a relative of Zobrist hashing in chess programs, where making a move changes the hash of the
position by adding and removing terms.

## The search

1. **Look up.** For each printed number, find the stored values in its rounding interval by binary search in
   the sorted values, once per scale. Each hit gives one candidate address.
2. **Vote.** For two columns, take the differences between all candidate pairs in each row. A difference that
   occurs in several rows is a promising column offset. The same is done with rows.
3. **Grow.** Start from a promising cell. Again and again, add the row or column whose best offset gains the
   most evidence. Then go back over each line and see if a better offset exists now. This is coordinate
   ascent: improve one unknown at a time while the others stay fixed.
4. **Peel.** Take away the cells that are explained and search again, since many tables combine several files.

## In the code

- [`Index`](../../src/tabletrace/link/addresses.py) computes the addresses with
  [`pair_hash`](../../src/tabletrace/link/addresses.py), and adds averages over seeds as extra numbers.
- [`link_table`](../../src/tabletrace/link/align.py) runs the loop of step 4.
- [`similarity`](../../src/tabletrace/link/words.py) compares labels with names, which breaks ties between
  results that happen to be equal.

## Trade-offs

| Alternative | Why not |
|---|---|
| Try every assignment | The number of combinations grows exponentially with the rows and columns |
| Hungarian algorithm: best one-to-one assignment, O(n³) | Needs a fixed list of runs and columns first, which nested files don't give, and rows may repeat |
| Record linkage by labels alone | "Ours" and `exp_final_v3` share no letters |

Greedy growth can stop at a local optimum. Several starting points make that rare, but there is no guarantee.

## Exercises

1. Add a third dataset to the example and check that both column differences are the same in each row.
2. Why does a table with a single row of numbers get no votes from step 2? What does
   `_list_seeds` in `align.py` do instead?
3. What happens to the addresses if two levels use the same (level, value) pair? Which operation would break,
   if XOR were used instead of addition?

## Interview questions

- *What does the lookup cost?* Sorting once is O(N log N). Each printed number then takes O(log N + hits).
- *Why hash at all?* Comparing sets of strings is slow. Comparing and subtracting 64-bit integers is fast and
  works on whole arrays at once.
- *How do you know the greedy search is good enough?* By measuring it on papers it has never seen
  (chapter 5).
