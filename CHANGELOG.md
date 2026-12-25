# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.10.1]

### Changed

- **Faster Docker images with universal Stockfish 19 binaries**: The Docker image now ships the official SHA-256-verified Stockfish 19 universal binaries (`x86-64` and `arm64`) with runtime CPU dispatch (AVX-512/AVX2/BMI2/SSE4.1 on `amd64`, `armv8-dotprod`/NEON on `arm64`) instead of fixed-ISA source builds. The runtime image drops `apt-get` (`libstdc++6` and `wget`) in favor of a stdlib Python healthcheck, reducing image size and cutting multi-arch CI build times dramatically.

---

## [3.10.0]

### Added

- **Configurable Stockfish engine pool**: New optional `ENGINE_POOL_SIZE`, `ENGINE_HASH_MB`, and `ENGINE_THREADS` environment variables control worker count, UCI `Hash` size (MiB), and UCI `Threads` per worker (defaults unchanged when unset). Lowering `ENGINE_POOL_SIZE` and `ENGINE_HASH_MB` significantly reduces idle memory on smaller hosts.

### Removed

- **Unused API endpoints** (breaking for scripts that call the API directly; the app never used them): `POST /api/import/start` (add a profile and use `POST /api/profiles/{id}/sync`), `POST /api/analyze`, `GET /api/stats/blunders`, `GET /api/stats/training`, `GET /api/stats/progress`, `POST /api/settings/theme/reset`, `POST /api/settings/board/reset`, `GET /api/settings/features`, `/api/backfill-tactics/*`, `GET /api/backfill-phases/pending`, `GET /api/backfill-eco/pending` and `GET /api/starred/{game_id}/{ply}`. The `/api/stats/blunders/by-*` endpoints stay.
- **`train-ui` options** `--source`, `--depth` and `--time`, which were accepted but ignored.

### Fixed

- **Missing chess pieces**: If your saved piece set was removed in an earlier release (`wikipedia`), the board now falls back to the default set.
- **Hung Stockfish processes**: Timed-out engines are now actually terminated by closing their transport, failed respawns fail only the affected task instead of stalling the worker, and shutdown quits all engines concurrently within a 5s bound.
- **Trainer empty-filter state**: When active filters hide every blunder, the trainer now shows the filtered-empty screen with a clear-filters action (and keeps review/due counts accurate) instead of pointing to imports.
- **Activity heatmap time zones**: Dates east of UTC now map to the right day cell instead of shifting a day early.
- **Threat highlights**: Defended pieces are no longer flagged as hanging.
- **Analysis progress counts**: Running jobs are now counted properly in the analysis progress API.

---

## [3.9.0]

### Added

- **Dashboard trend first**: The dashboard opens on one trend — your chosen metric over blocks of 20 games, with a plain verdict comparing your first and latest games, the other metrics beside it, and what to train next. A one-line library status replaces the stat cards.
- **Train a pattern from the dashboard**: The train button names your most frequent tactical pattern and opens the trainer on it, showing every blunder of that pattern for that visit without changing your saved filters.
- **Trainer result beside the board**: Your move and the best move appear as two mini boards next to the board instead of covering it. Reset, Show best move and Next sit under the board, and the trainer filters live in a drawer behind a one-line summary.

### Changed

- **Calmer, consistent look**: Charts are drawn in ink, and colours keep one meaning across the app — green for better, red for worse or your miss, yellow for the action to take. The activity heatmap (including the Ocean and Forest themes) follows suit; colours you picked yourself are kept.
- **Dashboard breakdowns**: Below the trend, breakdowns are grouped into three sections of ranked bars that highlight at most one clear leader. The library-by-source table moved to Management.
- **Other pages**: Headings read as sentences, Management keeps a single primary button (force-reclassify is marked as risky), Traps shows its totals as one line, and the theme settings describe what each colour actually paints.
- **Board display settings** moved from the trainer to Settings.

### Fixed

- **Dashboard numbers**: Colour and time-control rates count each game once, the trend compares your newest games, and blocks without blunders are no longer scored as perfect.
- **Accessibility**: Every page has a heading, landmarks and a skip link; focus rings are visible everywhere; buttons and badges meet WCAG AA contrast in both themes; trainer filters, results and move entry work with a keyboard and screen readers; reduced-motion preferences are honoured.
- **Phones**: Pages no longer scroll sideways at 390px, touch targets are 44px, and dashboard filters wrap.
- **Trainer filters**: Closing the filter drawer always loads a new puzzle, even right after the previous one.
- **Translations**: Percentages, centipawns and pawns are formatted for your language.

---

## [3.8.2]

### Fixed

- **`ALLOWED_HOSTS` breaking Docker health**: Setting `ALLOWED_HOSTS` no longer makes the container's healthcheck fail. `localhost` and `127.0.0.1` are now always accepted, so reverse proxies that skip unhealthy containers (e.g. Traefik, which answered `404 page not found`) keep routing. Other IP addresses still need to be listed.

---

## [3.8.1]

### Fixed

- **Test suite**: Frontend tests no longer fail intermittently after the Preact 11 upgrade. No changes to the app itself.

---

## [3.8.0]

### Added

- **Refutation on the result card**: After a puzzle, the trainer shows what you played, why the best move is better, and a "Show refutation" playback of how the opponent punishes the blunder.
- **Pawn-structure explanations**: Quiet best moves are explained by the pawn damage they cause, such as stripped king cover or doubled pawns.

### Changed

- **Engine and runtime**: The Docker image ships Stockfish 19. Running from source now requires Python 3.15.

### Fixed

- **Tactic attribution**: Blunders are no longer blamed for pins that were forced, and the best move no longer gets credit for the blunder's tactic. Existing puzzles are re-tagged on upgrade.
- **Accurate explanations**: Explanations no longer overstate material, threats or hanging pieces. A recapturable even capture is called a trade, claims the engine line doesn't back up are dropped, and draws by repeated checks are recognised.

---

## [3.7.0]

### Added

- **Dashboard next step**: The dashboard now suggests what to do next — import games, analyze imported ones, or widen filters that match nothing.
- **Fairer comparisons**: Dashboard charts show blunders per game, so periods and time controls with different game counts compare fairly.

### Changed

- **Dashboard layout**: Insights are reordered into coaching insights, further insights and library management, with compact growth metrics. Sections that ignore dashboard filters now say so.
- **Accuracy**: Move accuracy is computed from the drop in winning chances instead of raw centipawn loss, so moves in already-decided positions no longer drag it down.
- **`ALLOWED_HOSTS` default (action may be required)**: In no-login mode, the app now only accepts `localhost` and IP addresses unless `ALLOWED_HOSTS` is set, to block DNS-rebinding attacks. If you open a no-login install by hostname (e.g. `chess.home.lan`), set `ALLOWED_HOSTS` or requests will fail with `400 Invalid host header`.
- **Import limits**: Pasted PGN is capped at 100,000 characters and a single import at 10,000 games.

### Fixed

- **Black's moves**: Good moves as black are no longer graded "Not quite", the trainer's eval bar shows the right side, and conversion/resilience stats no longer flip black's evaluations twice.
- **Puzzle grading**: Answers are checked against the stored puzzle, including Chess960 games.
- **Dates**: Dashboard and trainer end-date filters include the whole last day, and dashboard times follow your timezone.
- **Background jobs**: Stopped jobs stay stopped; jobs cut off by a restart are marked failed instead of spinning forever; tactics backfill and imports for a deleted profile no longer leave jobs hanging; one large analysis no longer blocks everyone else's engine work.
- **Auto-sync**: Running or failing syncs are no longer re-dispatched every few minutes.
- **Data cleanup**: "Delete all data" removes everything in one step, and deleting a profile also removes its review cards (existing orphaned cards are cleaned up on upgrade).
- **Security**: Live updates only reach the user they belong to, `/ws` checks the request origin, post-login redirects are validated, the login rate limiter can't be bypassed with a forged `X-Forwarded-For`, and password checks no longer stall the server.

---

## [3.6.0]

### Changed

- **Instant move feedback**: Trainer moves now submit automatically, without a separate Submit action.

---

## [3.5.0]

### Changed

- **Stockfish 19**: Docker images and release CI now build with Stockfish 19.
- **Platform refresh**: Upgraded Python to 3.14 and refreshed backend and frontend dependencies.
- **Trainer actions**: Consolidated trainer move actions into a single panel.

---

## [3.4.0]

### Added

- **Dark mode**: Settings → Theme now has System / Light / Dark. Dark is a full warm palette rather than an invert, and the chessboard dims with the UI unless you've set custom board colors. Custom theme colors still apply to light mode only.

---

## [3.3.0]

### Added

- **Blunder Inbox — spaced repetition for the puzzles you get wrong**: Failing a puzzle now enrolls it into a review queue scheduled on expanding intervals (1, 3, 7, 16, then 35 days). The trainer shows how many reviews are due — a badge on the nav and a quiet row in the tools panel — and "Start reviewing" walks you through the due queue with a progress counter, ending on an inbox-zero screen.
---

## [3.2.2]

### Fixed

- **Show Threats actually shows threats again**: Toggling "Show Threats" highlighted nothing, in both the trainer and the game-review analysis board — square highlights were being routed through the board library's arrow-drawing API, which silently dropped them. Threat highlights (hanging pieces, checks) now render correctly, along with the square tints for blunder/best moves and tactic hints that were broken the same way but masked by the arrows still working.

---

## [3.1.8]

### Added

- **Interactive engine analysis on the game review page**: The `/game/{id}` review page now runs multi-threaded Stockfish directly in the browser (WASM via Web Worker). Features a live eval bar (White-POV), best-move arrows, threat highlights, and a user-adjustable multi-PV lines panel. Snap-back exploration lets you try alternative moves without leaving the game — the move list always reflects the real game, and one click restores it. Gated by the new `review.engine` feature flag (off by default, toggle in Settings → Pages). The review route is now cross-origin isolated (required for `SharedArrayBuffer` / multi-threading); fonts are self-hosted as a result.

---

## [3.1.7]

### Added

- **Replay the engine line after finding the best move**: When you play the best move, the result card now offers a "Play the line" button (and the `P` shortcut) to watch the full engine continuation play out on the board. Previously this replay was only available after a wrong move or via Show Best.
- **Clear cache from the UI**: New button to clear the application cache without dropping to the command line. In multi-user mode the cache is scoped and cleared per user.

### Changed

- **Fewer redundant UI refreshes from background work**: WebSocket events broadcast by the backend are now debounced, so background jobs like imports and analysis no longer trigger multiple rapid UI updates. The event-broadcasting layer was also hardened for reliability.

### Fixed

- **Consistent caching and stricter data isolation across auth modes**: Unified the cache-key derivation so single-user (`AUTH_MODE=none`) and multi-user (`credentials`) modes behave the same, and tightened user-scoping across web requests and background jobs so each account only ever sees its own games and data.

---

## [3.1.6]

### Fixed

- **Trainer keyboard shortcuts no longer break after toggling Show Threats**: Clicking a checkbox in Board Settings (Show Threats, Show Arrows, etc.) used to leave focus on the input, which silently swallowed every trainer shortcut — `B` for Show Best Move, `N` for Next, `R` for Reset, and so on — until you clicked elsewhere. Shortcuts now stay active when focus is on a checkbox or radio.

### Changed

- **"Play Full Engine Line" is now always on**: Removed the toggle from Board Settings. Revealing the best move always replays the full engine line so you can see the follow-up plan, not just the single best reply.

---

## [3.1.3]

### Added

- **Opt-in Sentry observability**: New `SENTRY_ENABLED=true` + `SENTRY_DSN=...` config wires the app to Sentry for error capture, request traces, and lightweight metrics covering background jobs, the chess engine pool, the WebSocket layer, and the periodic scheduler. Off by default, zero overhead when disabled. See `docs/environment.md` for the full env-var surface and metric/tag contract.

### Changed

- **Stricter `SECRET_KEY` validation**: The auth secret is now checked at startup with explicit failure on missing or trivially-weak values, replacing the previous silent fallback. `.env.example` documents the expected entropy.

---

## [3.1.0]

### Added

- **Multi-user authentication (opt-in)**: New `AUTH_MODE=credentials` mode turns Blunder Tutor into a multi-user instance. Adds sign-in, sign-up, and first-time-setup pages with invite-code bootstrapping, session cookies, and a per-user SQLite database so each account's games, settings, and progress stay fully isolated. Default `AUTH_MODE=none` preserves the existing single-user behaviour. All auth strings are localized across English, Russian, Ukrainian, Spanish, Polish, Belarusian, and Chinese.
- **Auth admin CLI**: `uv run python main.py auth <command>` for operators running a multi-user instance — `list-users`, `reset-password`, `revoke-sessions`, `delete-user`, `regenerate-invite`, and `prune-orphans`.
- **Tracked profiles**: New Profiles page lets you manage multiple Lichess and Chess.com accounts per user, mark a primary profile per platform, and view per-profile stats (games imported, ratings, last sync). Username validation hits the platform API live before saving, and deletion offers a choice between detaching the profile or removing its imported games.
- **Per-profile bulk import**: The Management page's bulk-import flow now targets a selected profile instead of a single global username, so games from each tracked account land under the right profile.
- **Periodic background sync**: New scheduler ticks every five minutes and pulls fresh games and rating snapshots for each tracked profile in the background — no manual import needed to stay up to date.

### Changed

- **Setup flow replaced by profiles**: The old single-username `/setup` onboarding step is gone. New users go straight to the Profiles page to add their first tracked account, and the legacy `username` field has been removed from settings.

---

## [3.0.0]

### Changed

- **Frontend rewritten to TypeScript and Preact**: Migrated the entire frontend from vanilla JavaScript to TypeScript with Preact islands architecture. Covers the trainer, dashboard, and settings pages.
- **Trainer page overhaul**: Major rewrite of the trainer page as Preact components with improved structure and interactivity.
- **Pre-move animations**: Puzzle transitions now play smooth piece animations before the user's turn, making the training flow feel more natural.

### Fixed

- **Settings persistence and panel stickiness**: Resolved issues with settings not saving correctly and side panels losing their sticky positioning.
- **Vim mode**: Fixed broken keyboard-driven navigation in the trainer.
- **Tactical puzzles empty state**: Corrected handling when no tactical puzzles are available.
- **Docker image vendored libs**: Fixed missing vendored libraries in the Docker build.

### Added

- **End-to-end test suite**: Introduced Playwright-based e2e tests with click interaction coverage, now required to pass before release.

---

## [2.2.1]

### Changed

- **Smarter trap detection with transposition support**: The trap detection engine now recognizes traps reached via move transpositions, not just exact move order. Expanded the trap catalog with significantly more pattern variations. Localized new labels across all seven languages.

### Fixed

- **README link layout**: Fixed link formatting and added blog post link in README.

---

## [2.2.0]

### Added

- **Game review page (experimental)**: Browse any analyzed game move-by-move with an interactive board, evaluation chart, and move classification highlights. Accessible from the trainer and starred puzzles via a "Review Game" link. Gated behind the `page.game_review` feature flag.

### Changed

- **Shared board layout CSS**: Extracted common board, context-tag, and layout styles from the trainer into a reusable `board-layout.css` stylesheet shared by both the trainer and game review pages.

---

## [2.1.6]

### Changed

- **Trap section game links**: Traps now link directly to the original game on Lichess or Chess.com.

---

## [2.1.5]

### Fixed

- **Dashboard style fixes**: Corrected visual issues in the dashboard layout.

---

## [2.1.4]

### Changed

- **Smarter blunder explanations for ignored threats**: The explanation engine now detects when a blunder ignores a piece that is already under profitable attack, and when the best move retreats a threatened piece to safety. Localized across all seven languages.

---

## [2.1.3]

### Changed

- **Draggable best-move panel**: The result card that shows after submitting a move is now a floating panel you can drag around the board area. Position is remembered across puzzles via localStorage.
- **Move submission feedback**: Submit button now pulses and the move prompt shows a spinner while the engine evaluates your move.

---

## [2.1.2]

### Changed

- **Chessground upgraded to 10.0.2**: Updated the vendored chessground library from 9.1.1 to 10.0.2, bringing rendering improvements and bug fixes.
- **Board coordinates toggle**: Added a trainer option to show or hide board coordinates (a–h, 1–8), with the preference saved across sessions.

---

## [2.1.1]

### Added

- **Trap move previews**: Traps page now shows an interactive sequence player that animates the key moves for each trap, making it easier to understand the pattern at a glance.
- **Growth tracking analytics**: New dashboard section with period-over-period comparisons for games played, blunders per game, and accuracy — helping you see improvement trends over time.

### Changed

- **Dashboard layout reordered**: Reorganized dashboard sections for a more logical flow, with growth metrics prominently placed.

---

## [2.1.0]

### Added

- **Vim-like move input**: Type moves in algebraic notation (e.g., `Nf3`, `e4`) directly from the keyboard in the trainer — no need to drag pieces. Includes auto-completion, disambiguation prompts, and full localization across all languages.
- **Custom dropdown component**: New reusable dropdown with dividers and improved styling, replacing native selects on management and settings pages.

### Changed

- **Dashboard filters redesigned**: Rebuilt the dashboard filter section from scratch with a cleaner layout, better date range controls, and improved responsive behavior. Changed default font.
- **Heatmap reworked**: Improved heatmap rendering and styling on the dashboard.
- **Design token consolidation**: Migrated hardcoded colors, spacing, and typography values across all pages to CSS custom properties for better theme consistency.
- **CSS class cleanup**: Replaced inline styles and ad-hoc classes across all pages (trainer, dashboard, settings, management, setup, starred, traps) with shared utility classes.
- **Chessboard always visible**: Fixed trainer layout so the board stays in the viewport without being clipped.

---

## [2.0.4]

### Changed

- **Trainer layout overhaul**: Improved vertical fit so the board and controls sit within the viewport without scrolling. Removed the session subheader, reorganized action buttons, and made the top header sticky for a cleaner, more consistent experience.
- **Landing page polish**: Visual tweaks to the public landing page for better readability and appeal.

### Internal

- **Test suite refactor**: Large-scale restructuring of the test suite — consolidated shared helpers/factories, expanded coverage for the database layer and puzzle services.

---

## [2.0.3]

### Added

- **Game-phase filtering on dashboard**: Filter blunder statistics by game phase (opening, middlegame, endgame) directly from the dashboard.
- **Sponsor links**: Added GitHub sponsorship info for supporting the project.
- **Demo links**: Added direct links to the live demo from the README and landing page.

### Changed

- **Dashboard filter refactor**: Simplified and cleaned up the stats repository and API layer, reducing code duplication across filter handling.
- **Landing page refresh**: Streamlined the landing page markup and styles.

---

## [2.0.2]

### Added

- **Demo mode database**: Ship a pre-built SQLite database so the hosted demo starts with real games and blunders out of the box, no setup required.
- **Plausible analytics**: Optional, privacy-friendly analytics via Plausible for the demo server — configured through `PLAUSIBLE_DOMAIN` / `PLAUSIBLE_SCRIPT_URL` env vars.
- **Pre-commit hooks**: Added prek pre-commit configuration to enforce linting and formatting on commit.

---

## [2.0.1]

### Added

- **Play full engine line**: In the trainer, you can now step through the entire best engine continuation instead of seeing only the first move.

### Changed

- **Smoother onboarding**: Platform usernames are validated before saving, and game download + analysis starts automatically after setup — no extra clicks needed.
- **Frontend modularization**: Split large trainer and dashboard scripts into focused modules (state, filters, UI, charts, etc.) with a shared event bus. Added comprehensive frontend tests.

---

## [2.0.0]

### Changed

- Complete redesign of the application. Punchy, not-looking like an AI blob. It has its ups and downs, provides better UX and clarity, still has several stylistic issues, but I'll fix them along the way.

## [1.7.4]

### Changed

- **PV-first blunder explanations**: Reworked the explanation engine to lead with the principal variation (PV) line and use static templating, producing clearer and more understandable descriptions of why a move was a blunder.
- **Board images reworked**: Updated all screenshot assets in the README. Disabled board coordinates display due to unreliable rendering across browsers.

---

## [1.7.3]

### Changed

- Minor adjustments to blunder explanation wording and formatting.

---

## [1.7.2]

### Fixed

- **Dashboard stats consistency**: Proper filtering by game types and date ranges across all dashboard widgets — previously some charts ignored active filters.

---

## [1.7.1]

### Fixed

- **localStorage not cleared on data wipe**: Clicking "Remove all data" left stale filter state in localStorage, causing phantom filters on next use.
- **Incorrect gameType filtering in dashboards**: Dashboard charts applied game type filters incorrectly, showing data from unselected time controls.

---

## [1.7.0]

### Added

- **Manual PGN import** (experimental): Import games by pasting PGN text directly, without needing a Lichess/Chess.com account. Feature-flagged and switched off by default.
- **Favourite puzzles** (experimental): Star/unstar blunder puzzles during training to build a personal collection of positions worth revisiting. Dedicated `/starred` page with list view. Feature-flagged under `trainer.starred`.
- **Debug info for game analysis** (experimental): New `GET /api/games/<game_id>/debug` endpoint and optional 📋 Debug button in the trainer (behind `debug.copy` feature flag) that copies a full diagnostic snapshot — metadata, PGN, move-by-move analysis table, and blunder summary.
- **Improved blunder descriptions**: Detect hanging-piece missed captures and mate-in-1 misses in explanations.

### Changed

- **Blunder classification aligned with Lichess**: Dead-end positions where mate was already predicted are no longer classified as blunders, reducing false positives.
- **Dropped legacy username resolution**: Removed old username-resolving code path that was superseded by the Setup/Management page flow.

---

## [1.6.1]

### Fixed

- **False blunder classification in mate-predicted positions**: Positions where Stockfish already predicted a forced mate were incorrectly marking every subsequent move as a blunder. Adopted Lichess-style logic to handle these dead-end positions correctly, significantly reducing inflated blunder counts.

---

## [1.6.0]

### Added

- **Traps & gambits detection** (experimental): Pattern-matching engine that identifies known opening traps (Scholar's Mate, Fried Liver, Fishing Pole, etc.) in your analyzed games. Tracks whether you sprung or fell into each trap. New dedicated `/traps` page with a trap catalog, per-trap stats, and game history. Dashboard summary card shows trap encounter counts.

### Changed

- **Settings page no longer manages usernames**: Lichess/Chess.com usernames are now configured exclusively through the Setup page (initial onboarding) and the Management page (import form). Removes the confusing duplication where usernames appeared in both Settings and Management.

### Fixed

- **Locale and feature flags not applied to navigation**: Switching language or toggling features required a full backend process restart to take effect in the navigation bar and other imported macros. Root cause was Jinja2 caching `env.globals` (including `t()`, `has_feature()`) at macro import time. Fixed by adding `with context` to all `{% from "_nav.html" import ... %}` directives so macros always receive the current request's globals.
- **Saved locale lost on server restart**: The locale preference stored in the database was never loaded into the in-memory cache on application startup. After a process restart, the app fell back to English (or Accept-Language) until the user changed language again. Now `lifespan` seeds `_locale_cache` from the DB, and `_detect_locale` falls back to a DB read when neither cookie nor cache is available.
- **Locale cookie set only client-side**: The `POST /api/settings/locale` endpoint now sets the `locale` cookie via a `Set-Cookie` response header instead of relying on client-side JavaScript, making locale persistence more reliable.

---

## [1.5.0]

### Added

- **Conversion & resilience rates**: New dashboard widget showing how well you convert winning positions into wins and save losing positions. Tracks games with advantage/disadvantage and their outcomes. New API endpoint `GET /api/stats/conversion-resilience` with date range and time control filtering. Feature-flagged under `dashboard.conversion_resilience`.
- **Collapse point analysis**: Dashboard visualization of when you typically make your first blunder in a game. Shows average/median collapse move, distribution chart bucketed by move ranges, and clean game count. New API endpoint `GET /api/stats/collapse-point`. Feature-flagged under `dashboard.collapse_point`.
- **Engine rate limiting in demo mode**: Per-IP throttling on engine-hitting endpoints (`/api/puzzle`, `/api/submit`, `/api/analyze`) using `fastapi-throttle`. Default: 30 requests per 60 seconds. Configurable via `DEMO_THROTTLE_RATE` env var (format: `requests/seconds`, e.g. `10/30`). Responses include `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` headers. No-op in normal (non-demo) mode.


### Fixed

- **Hanging piece detection in explanations**: Improved accuracy of hanging piece detection in blunder explanations — no longer misidentifies defended pieces as hanging.

---

## [1.4.0]

### Added

- **Demo mode**: Read-only deployment mode (`DEMO_MODE=true`) for hosting a public demo. `DemoModeMiddleware` blocks all mutation endpoints (setup, jobs, settings, data wipe) with 403 responses. Templates conditionally hide action buttons. Persistent top banner with link to self-hosting instructions. Trainer puzzle solving and all GET endpoints remain fully functional.
- **Beginner-friendly blunder explanations**: Natural-language explanations of why a move was a blunder and what the best move achieves, shown in the trainer after the best move is revealed. Template-based explanation generator using `python-chess` detects: hanging pieces, exposed pieces, bad captures, checkmate, check+capture, tactical patterns (fork/pin/skewer/discovered/back rank/hanging), simple captures, and cp-loss fallback. Null-move threat detection for quiet best moves (e.g., "The best move Nh4 creates a bishop threat" when the knight clears a diagonal). Best-line material analysis for combinations. Two-phase i18n architecture: `generate_explanation()` returns i18n keys with parameters, `resolve_explanation()` formats them via `TranslationManager` for the active locale.
- **Grammatical case support for piece names**: Slavic translations (Russian, Ukrainian, Polish, Belarusian) now use correct noun declensions in explanation templates. Case-specific keys (`.gen`, `.acc`, `.inst` suffixes) for all six chess pieces across all four Slavic locales (18 new keys per locale).


### Changed

- **README restructured** for clarity, Docker quick-start command fixed, GitHub release annotations for Docker images.

### Fixed

- Explanation no longer shows "wins material with a none" when tactical pattern is `None` — the string `"None"` from pattern labels is now filtered out.
- Belarusian declension of "ферзь": oblique cases now correctly use "фярзя"/"фярзём" (яканне rule for unstressed vowels).

---

## [1.3.0]

### Added

- **Position difficulty scoring** (#14): Blunders scored 0–100 based on legal move count and best move type (captures/checks are easier to find). New `difficulty` column in `analysis_moves`, dashboard difficulty breakdown chart, and trainer difficulty filter.
- **Weighted puzzle selection** (#13): Puzzles for frequently-failed tactical patterns appear more often in training. Based on per-pattern failure rates from puzzle attempt history.
- **Grouped opening breakdown** (#16): ECO openings on the dashboard are now grouped by base opening name (e.g., all Sicilian variations collapse under one row) with aggregated stats. Added Lichess and 365chess learning links, and visual hierarchy for variation/sub-variation names.

### Changed

- **Blunder filtering** (#10): Skip blunders in already-lost positions (eval < −300cp) and positions that remain comfortably winning after the blunder (eval > +300cp). These low-value positions no longer appear in training.
- **Dashboard WebSocket performance** (#17): `job.progress_updated` events are now debounced (2s) instead of triggering a full stats reload on every event, reducing backend load and UI jank during analysis.

## [1.2.0]

### Changed

- Introduce EnginePool / WorkCoordinator - a persistent worker-per-engine pool that replaces the previous pattern of spawning a fresh Stockfish process per game. Engines are long-lived, reused across games, and auto-configure Threads and Hash for better hardware utilization.
- Worker-per-engine pattern: N Stockfish processes with N async workers consuming from a shared queue
- WorkCoordinator facade with submit() / drain() / shutdown
- Per-task timeout (default 300s) with automatic engine kill & respawn
- Callers (GameAnalyzer.analyze_bulk, AnalyzeGamesJob, AnalysisService) submit closures instead of managing engine lifecycle themselves- Pass game=game_id to engine.analyse() to preserve transposition table across positions within the same game (previously flushed every call)
- Pre-collect all positions, evaluate each once, and derive both before/after evals from the position array — halves the number of engine.analyse() calls per game
- Keep full move stack in board copies for better Stockfish continuity
- Parse only INFO_SCORE | INFO_PV instead of INFO_ALL- Add write_transaction() context manager with per-db-path asyncio.Lock to serialize writes, fixing "database is locked" errors under parallel analysis
- All repository write methods migrated to use write_transaction()
 Pipeline executor (pipeline/executor.py)
- Batch mark_steps_completed() into a single call after all steps run
 instead of one DB write per step
- AnalyzeGamesJob watches for cancellation via EventBus subscription
- Centralize default depth in constants.DEFAULT_ENGINE_DEPTH

### Fixed

- Blunder stats calculation now respects original player blunders only.

## [1.1.0]

### Added

- **Entitlements engine**: Extensible feature flags system allowing users to enable/disable parts of the application (e.g., dashboard charts, trainer, heatmap) from settings
- **Feature toggles UI**: New settings section with toggleable switches for each application feature, with changes reflected across navigation, dashboard, and trainer

### Fixed

- **Locale application**: Fixed locale not being applied correctly on both backend and frontend after changing language in settings

## [1.0.1]

### Added

- **Polish locale**: Full Polish (Polski) translation with proper chess terminology and ICU plural rules (one/few/many)
- **Ukrainian locale**: Full Ukrainian (Українська) translation with chess terms (дебют, мітельшпіль, вилка, зв'язка) and one/few/many/other plurals
- **Belarusian locale**: Full Belarusian (Беларуская) translation with chess terms (дэбют, мітэльшпіль, відэлец, звязка) and one/few/many/other plurals
- **Spanish locale**: Full Spanish (Español) translation with chess terms (apertura, medio juego, horquilla, clavada, enfilada) and one/other plurals
- **Chinese locale**: Full Simplified Chinese (中文) translation with chess terms (开局, 中局, 残局, 捉双, 牵制, 串打)

## [1.0.0] - 2026-02-06



This release is quite huge, but focuses more on internals, code organization and stability.

### Added

- **Favicon**: Added site favicon
- **Frontend tests and linting**: ESLint configuration and test suite for JavaScript modules (API client, color utils, eval bar, filter persistence, heatmap, job card, progress tracker)
- **Chessground integration**: Switched chessboard rendering to Lichess's Chessground library for a more polished board experience
- **Vendored third-party dependencies**: Bundled Chart.js, chess.js, htmx, and Chessground for offline/self-contained deployments
- **LICENSE and THIRD_PARTY_LICENSES**: Added project license and third-party attribution docs
- **Game links**: Links to the original game on Lichess/Chess.com from trainer and analysis views

### Changed

- **Accuracy metric**: Replaced Centipawn Loss (CPL) with Accuracy percentage across the dashboard and analysis views
- **Frontend modularization**: Split monolithic JS files into focused ES modules (API client, WebSocket client, filter persistence, color input, progress tracker, board adapter, arrows, highlights, threats, eval bar)
- **CSS modularization**: Extracted per-page stylesheets (dashboard, settings, setup) and reworked partial/nav styles
- **Stockfish version bump**: Updated Stockfish version in the local Dockerfile

## [0.9.1] - 2026-02-05

### Added

- Additional board color presets and piece sets

## [0.9.0] - 2026-02-05

### Added

- **Puzzle completion heatmap**: New GitHub-style activity heatmap on the dashboard showing daily puzzle practice
- **Dashboard time control filter**: Filter all dashboard statistics by time control (bullet, blitz, rapid, classical, correspondence)
- **Chessboard styling**: Customize board colors and piece sets in settings
- 6 board color presets (Brown, Blue, Green, Purple, Gray, Wood)
  - 6 piece sets (Wikipedia, Alpha, California, Cardinal, CBurnett, Merida)
  - Custom color picker for light and dark squares
  - Live preview in settings page

### Fixed

- Settings page now correctly saves and loads user preferences

## [0.8.0] - 2026-02-04

### Added

- **Game type filtering**: Filter blunders by time control (bullet, blitz, rapid, classical, correspondence)
- **Color filtering**: Filter blunders by player color (white/black) in trainer
- **Blunders by Game Type chart**: New dashboard visualization showing blunder distribution across time controls
- **Collapsible filter panel**: Reorganized trainer UI with all filters in a clean, collapsible panel

## [0.7.0] - 2026-02-03

### Added

- Add tactics detector and visualizer

## [0.6.0] - 2026-02-03

### Added

- Theme engine for customizable UI styling

## [0.5.0] - 2026-02-03

### Added

- Performance breakdowns by day and hour in statistics
- Engine version info display
- Legal move highlights in the training UI
- Automatic analysis upon game re-import
- "Remove all data" button for complete data cleanup

### Changed

- Updated Stockfish to version 18
- Default move time changed to 2 seconds

### Fixed

- ECO (Encyclopedia of Chess Openings) look-up job
- Periodic sync job reliability

## [0.1.0] - Initial Release

Initial release of Blunder-Tutor with core functionality:

- Fetch games from Lichess and Chess.com
- Analyze games with Stockfish to identify blunders
- Training interface to practice blunder positions
- Web UI and CLI interfaces
