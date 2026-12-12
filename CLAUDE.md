## Comments and docstrings

Comment only what the code can't show, such as a constraint or the reason for a choice; a comment that restates the function name is noise. Keep comments rare: well under 10% of methods.
Leave types, return types and exceptions out of docstrings; type hints carry the types.

## Project Overview

Blunder-Tutor is a chess training application that fetches games from Lichess and Chess.com, analyzes them with Stockfish to identify blunders, and provides a training interface to practice those positions. For system context, components, data flows, boundaries, and architectural decisions see [`docs/architecture/overview.md`](docs/architecture/overview.md). For creating or updating architecture diagrams see [`docs/diagrams/how-to-diagram.md`](docs/diagrams/how-to-diagram.md).

## Issue Tracking

This project uses **Trekker** for issue tracking. CLI commands work for any LLM agent.

**Quick reference:** `trekker ready` (find work), `trekker search "<keyword>"`, `trekker task show <id>`, `trekker task update <id> --status in-progress|completed`.

**Workflow:** `trekker ready` → find issue → `update --status in-progress` → follow steps, `uv run pytest tests/ -v` after each, `make fix`, `make check` → `update --status completed`. When adding new work: analyze codebase first, break into verifiable steps, consider localStorage/DB persistence and data-wipe cleanup.

## Type Checking

Python is type-checked with ty: `make typecheck/be` is the fast loop, `make check` runs everything before you finish. Fix type errors; never silence them with `# ty: ignore`, `# type: ignore`, `@no_type_check`, `cast()` or `Any`. Regenerate `ty-baseline.json` (`make typecheck/be-baseline`) only to drop fixed diagnostics, never to absorb new ones. Details: [`docs/development/type-checking.md`](docs/development/type-checking.md).


## Guides

- Browser automation and screenshots: [`docs/development/agent-browser.md`](docs/development/agent-browser.md)
- Debugging game analysis, classifications, and eval swings: [`docs/development/debugging-game-analysis.md`](docs/development/debugging-game-analysis.md)
- Writing tests: [`docs/development/writing-tests.md`](docs/development/writing-tests.md)
- Type checking with ty, the baseline, and typing patterns: [`docs/development/type-checking.md`](docs/development/type-checking.md)
- Cross-cutting feature gotchas: [`docs/development/common-gotchas.md`](docs/development/common-gotchas.md)
- Frontend development: [`docs/development/frontend.md`](docs/development/frontend.md)
- Backend lifecycle, DI, jobs, storage, and runtime limits: [`docs/platform.md`](docs/platform.md)
- Translations and locale handling: [`docs/i18n.md`](docs/i18n.md)
- Metrics, spans, logging, and telemetry privacy: [`docs/conventions/observability.md`](docs/conventions/observability.md)


## Common Commands

For the full target list run `make help`. Beyond that, these are the gotchas not derivable from the Makefile:

```bash
# Run a single test
uv run pytest tests/test_file.py::test_name -v

# Start the app (default localhost:8000)
uv run python main.py

# Credentials-mode E2E auth flow — the built-in webServer rebuilds the Vite
# manifest AND wipes the tmp DB on each run (surprising side effects):
cd e2e && npx playwright test --config playwright.auth.config.ts
```
