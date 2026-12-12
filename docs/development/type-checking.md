# Type Checking (ty)

Python is type-checked with [ty](https://docs.astral.sh/ty/), pinned in `pyproject.toml` (`[tool.ty]` holds the config).

## Commands

- `make typecheck/be`: the gate. Fails on any diagnostic not recorded in `ty-baseline.json`. Runs in the pre-commit hook, CI, and a Claude Code Stop hook (`scripts/hooks/stop_check.sh`, together with `typecheck/fe`) that blocks an agent's first attempt to finish while it fails.
- `make check`: lint, type checks and tests for everything. Run it before finishing a change.
- `uv run ty check`: every diagnostic, baseline ignored. `uv run ty check | tail -1` prints the count.
- `uv run ty check path/to/file.py`: diagnostics for the files you are working on.

## The baseline

`ty-baseline.json` lists the diagnostics that existed when ty was adopted (EPIC-23). It only shrinks, and is deleted once empty.

- After fixing diagnostics, run `make typecheck/be-baseline` and commit the updated file. CI fails when the baseline still lists diagnostics that are gone.
- Moving code can also require `make typecheck/be-baseline`, because entries are matched by file, rule and column.
- CI fails a PR whose baseline gained entries for any file and rule compared with `main` (`scripts/check_ty_baseline.py`). Regenerating the baseline never makes a new diagnostic acceptable.

## No suppressions

A suppressed diagnostic is a type-design problem left in place. Fix the types instead.

- `# ty: ignore`, `# type: ignore` and `@no_type_check` are banned: `make lint/be` greps for them and a Claude Code hook (`scripts/hooks/python_guard.sh`) rejects edits that add them.
- `[tool.ty.analysis] respect-type-ignore-comments = false`, so a mypy-style comment could hide nothing from ty anyway.
- Don't reach for `cast()` or `Any` to make a diagnostic go away. `Any` is for genuinely dynamic data, such as external JSON before it is validated.
- If something truly can't be typed (a tool limitation), stop and ask the owner. Don't add a rule override in `pyproject.toml` on your own.

## Patterns

- **Database rows**: map `aiosqlite.Row` to a dataclass at the repository boundary and return that, not the row or `dict[str, object]`. `Row.__getitem__` is untyped, so passing rows on hides every downstream error. Example: `_row_to_profile` in `repositories/profile.py` with its dataclasses in `repositories/profile_types.py`.
  - Since `Row` reads are `Any`, ty reaching zero proves nothing here. The real finish line: `row[...]` appears only in `_row_to_*`/`_rows_to_*` mappers or fetch helpers, no other helper takes a `Row`, and no internal value is typed `dict[str, object]`.
  - Take each field's nullability from the schema and the SQL, not from what quiets ty: `AVG`/`SUM` over no rows, `LEFT JOIN` aggregates and `CASE` without `ELSE` are all nullable.
  - When several queries share a shape, alias the varying column to one name (`AS bucket_id`) so a single row type fits them all. Example: `_BucketRow` in `repositories/stats_repository.py`.
- **API results**: a repository returns frozen dataclasses, never `dict[str, object]`. When a route's response has the same shape, that dataclass is the route's `response_model` too: FastAPI accepts stdlib dataclasses, so there is no pydantic twin to keep in sync. When the route adds or computes fields, the web layer keeps its own model and builds it with an explicit constructor. Examples: `repositories/stats_types.py` and the routes in `web/api/stats.py`.
  - Use tuples for collections, so cached results can't be mutated.
  - FastAPI does not re-validate a returned instance of the response dataclass, so its field types are the only check on the JSON contract: take nullability from the schema and the SQL (e.g. `DATE()` returns NULL for an unparseable value).
  - Field descriptions for OpenAPI go in attribute docstrings, with `__pydantic_config__ = ConfigDict(use_attribute_docstrings=True)` (a shared module constant is fine) in the class.
- **Read-only dict parameters**: annotate as `Mapping[str, ...]`, not `dict`, so callers can pass any mapping.
- **Protocols over concrete classes**: when a function needs a few methods, type it with the protocol the DI container provides (e.g. `ProfileRepository`), not the SQLite implementation. Tests can then pass fakes that satisfy the protocol.
- **FastDepends `@inject` functions our code calls directly** (job runners, scheduler dispatch): declare injected parameters as defaults, `repo: GameRepository = Depends(get_game_repository)`. Callers omit them and the type checker accepts the call; the `Annotated[X, Depends(...)]` form makes every call look like it is missing arguments. FastAPI routes keep `Annotated`, since only the framework calls them.
- **NewTypes in tests**: build ids with their constructors (`UserId("bob")`), not bare strings.
- **Narrowing in tests**: `assert value is not None` before using an optional result; it is also a real assertion.
- **Mocks**: autospec mocks of typed APIs (`create_autospec(...)`, see `tests/helpers/engine.py::make_pool_engine`). A hand-rolled mock can invent methods the real class lacks.
