# ResearchOS engine

Checks the numbers in a LaTeX paper against the experiment results behind them.

Status: Phase 0. This version tests one question: can the numbers in a paper's tables be linked to
the right experiment results automatically, on real projects? Nothing here is released yet.

- [Phase 0 task plan](docs/plans/2026-12-23-phase-0-linking.md)
- [Learning chapters](docs/learn/README.md)
- [Design decisions](docs/adr/)

## Development

```
uv sync
uv run pytest
uv run ruff check .
uv run mypy
```
