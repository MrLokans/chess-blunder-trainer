## Test Conventions

- Use classes to group tests by feature/method under test.
- Use module-level functions only for trivial one-off checks.
- Prefer `pytest.mark.parametrize` over copy-paste test methods that vary only in input/output.
- Use shared helpers and factories from `tests/helpers/` instead of local copies:
  - `tests/helpers/engine.py` — `make_test_client`, `mock_engine_context`, `create_mock_engine`, `make_pool_engine` (autospecced `UciProtocol` for `EnginePool` tests)
  - `tests/helpers/pipeline.py` — `make_pov_score`, `make_move_eval`, `make_mock_context`
  - `tests/helpers/stats_db.py` — `insert_test_game`, `insert_test_move`
  - `tests/helpers/factories.py` — `make_blunder`, `make_mock_game`, `make_event` (any `Event`; production code uses the typed `create_*` factories), `write_analysis` (analysis rows for one game)
  - `tests/helpers/seeding.py` — `insert_game_index_row`, `make_pgn` (canonical `game_index_cache` row seeder; use instead of hand-writing raw `INSERT`s — schema-version-specific migration tests excepted)
- No docstrings that restate the test method name.

## What Makes a Test Worth Keeping

A test earns its place only if it fails on a realistic bug in our code that nothing else catches: not ty, and not another test. Check that before committing, by breaking the code the test claims to guard (drop the branch, flip the condition, ignore the argument), running the test, seeing it fail, and restoring the code.

- Don't test the language, a library or the type checker: no `isinstance` after construction, no protocol-conformance tests, no pinning python-chess arithmetic. Delete a parameter nothing passes instead of testing it.
- Drive the public entry point (a job's `execute`, an HTTP route) with real repositories on the per-test SQLite database, and fake only the edge: the engine process (`make_pool_engine` under a real `WorkCoordinator`) or the analyzer (`FakeAnalyzer` in `tests/background/test_analyze_games_job.py`). Calling a private method with a handful of `MagicMock`s ties the test to the code's shape and lets it assert states production never reaches.
- Assert on stored state and returned results, not on which calls were made: `list_unanalyzed_game_ids() == ["bad"]`, not `progress.assert_awaited_once_with(1)`.
- Pin exact values: `result == {"games_processed": 2, "moves_updated": 1}`, never `>=`, and never an assert inside `if x:` that can silently skip.
- Seed the state production would be in. A flag test must seed data on which the flag changes the outcome; the ECO force test marks the ECO step done first, or force makes no difference.
- Give every refusal test an accepting sibling, or a guard that always refuses passes. Parametrize both sides in one test, as `test_stop_cancels_only_unfinished_jobs` does.
- When code chooses between branches, seed data where the branches disagree: the status test has a running job and a newer finished one, so "prefer running" is visible.
- For copy-pasted handlers, seed every sibling type at once (`STATUS_ENDPOINTS` in `tests/web/test_jobs_api.py`), so a pasted wrong constant returns the wrong row.
- Check security and middleware rules over HTTP rather than through the helper they call: the HSTS tests catch the middleware bypassing `is_https_request`.
- To test that an endpoint starts a job without running it, override `get_event_bus` with a recording bus and assert on the published request (`RecordingBus` in `tests/web/test_jobs_api.py`).
- Synchronise on events, never on sleeps, and put a short `asyncio.timeout` on every wait, so a broken feature fails fast instead of hanging the suite (`WatchedEventBus` in the analysis job tests).
- Frontend: `await expect(call).rejects.toMatchObject({ status, message })`, never `try`/`catch` with the assert inside the `catch`.
- A focused unit test next to broad corpus tests (`test_blunder_cases`, the snapshot) must pin something they don't, such as the order of `pieces`.
- Name the test after the behaviour that makes it fail: `test_force_does_not_count_a_game_it_could_not_load`.

## E2E (Playwright) Conventions

- Locate elements by `data-testid` (kebab-case, e.g. `profile-add`), a stable `id`, or a `data-value` holding the code value (`data-value="blitz"`), never by visible text: UI strings are translated and the locale is server-global. `e2e/eslint.config.ts` rejects `getByText`/`getByLabel`/`getByRole({ name })`/`hasText`; disable it per line only when matching user data such as a username.
- Shared primitives take a `testId` prop (`Button`, `Badge`, `Segmented`); `Tabs` emits `tab-<key>`, `ConfirmDialog` emits `confirm-dialog-{confirm,secondary,cancel}`.
- Wait for app state, not time: the trainer board exposes `data-movable` (`white`/`black`/`none`) and `data-orientation`, updated when chessground actually accepts moves.
- Specs that change server-global state (feature flags, locale, direct DB writes) go in `GLOBAL_STATE_SPECS` in `e2e/playwright.config.ts`; they run one at a time after the parallel suite.
