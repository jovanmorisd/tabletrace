# Held-out papers

Eleven papers from ten projects, taken in the order fixed in `../order.json` before the linker existed.
They were labelled by reading the tables and the result files, without running the linker, and
committed before the linker was scored on them. The linker was frozen first (tag
`linker-frozen-phase-0`).

Skipped: `ZenMux/zenmux-arena` (sixth in the order), because it holds 267 MB of results and a run is
meant to finish in about a minute.

One label is known not to hold: `brain_to_image`, `tab:hyperparameters`, row 2, column 3 prints
10^-3, which the number reader takes for 10. It stays in, because it is a real miss.
