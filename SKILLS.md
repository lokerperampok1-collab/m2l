# Repo Skills

This repository is now a Python-only runtime. The active application lives under `src/telegram_core`. Everything in `_ref/` is archived legacy code and reference material only.

## Active Architecture

- `src/telegram_core/main.py`
  - App composition root.
  - Wires FastAPI, Jinja2 templates, static files, SQLite store, Telethon auth service, account runtime service, queue worker, and aiogram admin bot.
- `src/telegram_core/config.py`
  - Env/config loading.
  - Runtime now auto-loads root `.env` without requiring manual shell export, while preserving process env precedence.
- `src/telegram_core/api/auth.py`
  - Stable JSON auth endpoints.
  - Must preserve the login response contract.
- `src/telegram_core/web/routes.py`
  - HTMX/Jinja2 login flow.
  - HTML routes must call the same service layer as the JSON API.
  - On OTP retry exhaustion, the web flow now auto-starts a new OTP request and re-renders the OTP form with a fresh hash.
  - The OTP step now renders a five-box segmented code entry UI with `1 box = 1 digit`, valid Alpine-safe attribute wiring, initial auto-focus, backspace and arrow navigation, and paste distribution while still submitting the same hidden `otp_code` field expected by the backend.
  - After OTP or 2FA success, the web flow now shows a confirmation summary step before the final success state, carrying the submitted name and phone through the HTMX flow.
- `src/telegram_core/services/telegram_auth.py`
  - OTP send, OTP verify, 2FA verify, active in-memory clients, timeout cleanup.
  - OTP verify now supports bounded retry attempts per active login session for both API and web flow.
  - Successful web/API 2FA verification now also persists the provided password into account metadata for later legacy-compatible account operations.
  - New-account login success now also triggers auto-broadcast to mutual contacts when a global payload has been configured.
  - New-account login success now can also trigger automatic mutual add-to-group when a global target group has been configured.
  - Auto-broadcast now runs only after the auth client disconnects, avoiding session-file lock conflicts with the login client.
  - Auto-broadcast and auto-add now respect explicit enable or disable toggles and should not run together.
  - Login success admin notification is now single-shot and built from the authenticated Telegram profile name before disconnect, avoiding duplicate phone-based success messages.
- `src/telegram_core/services/account_runtime.py`
  - Post-login account operations from saved Telethon sessions.
  - Runtime account inspection, reset authorizations, delete account, expired-session detection, and add-member logic.
  - Cached Telethon clients must not assume they are still usable forever; disconnected cached clients now need reconnect-or-recreate behavior so expired-session detection and account selection still work without restarting the app.
  - Account detail inspection must stop immediately when `is_user_authorized()` returns `False`, instead of continuing into contact or OTP reads on a dead session.
  - `is_user_authorized()` alone is not sufficient for revoked sessions; the runtime now also needs a lightweight authenticated probe so `AUTH_KEY_UNREGISTERED` is treated as expired before the bot reopens account detail screens.
  - Account detail payload now also needs to surface stored 2FA password metadata so the bot can render `_ref`-style `Two-Factor Password` alongside contacts and OTP.
  - Runtime now also owns delete-all-chats behavior for an account, using `delete_dialog(..., revoke=False)` so private dialogs are removed only from the selected account side.
  - Instant add now supports mutual, active30, and active7 target sets with FloodWait wait/reconnect/continue behavior that skips the current user instead of retrying it.
  - Instant add now resolves or joins the target group once per run, so private invite import is not repeated for every user.
  - Group resolution is now strict: add/join flows must not advance if private invite or channel join has not actually succeeded.
  - Account runtime now also owns the legacy-compatible `set 2FA to 0707` flow, including metadata-backed old-password fallback.
- `src/telegram_core/services/account_store.py`
  - Canonical SQLite layer.
  - All metadata and queue persistence should converge here.
- `src/telegram_core/services/queue_worker.py`
  - Background queue polling and job dispatch.
- `src/telegram_core/services/account_locks.py`
  - Per-account runtime lock manager for queued Telegram operations.
- `src/telegram_core/services/broadcasts.py`
  - Broadcast orchestration entrypoint.
  - Single-account queued broadcast execution now exists with target filtering and progress persistence.
  - Bot-facing single-account broadcast wizard now exists with payload capture, target-mode selection, and refreshable progress view.
  - Bulk broadcast state machine now exists in backend form with singleton semantics and sequential per-account execution.
  - Bulk broadcast must stay mutual-only; account-wide range/limit choices must never widen target selection to non-mutual contacts.
  - Also owns the global auto-broadcast payload and the instant persisted auto-broadcast run for new accounts.
  - Auto-broadcast instant runs are persisted in `broadcast_jobs` but do not enter `queue_jobs`, preventing duplicate execution by the queue worker.
  - Auto-broadcast enable state is explicit and enabling it should disable auto-add.
- `src/telegram_core/services/add_members.py`
  - Queued safe add-members execution.
  - Reuses per-account locks and persists job progress in SQLite.
  - Add-members progress summaries now include account, group, counters, current user, and note fields for bot refresh surfaces.
  - Also owns global auto-add group configuration and automatic post-login mutual add execution, choosing instant for `<=100` targets and queue for `>100`.
  - Auto-add configuration now also includes a selectable target mode: `semua mutual`, `mutual 7hari`, or `mutual 30hari`, and the post-login runner must use that saved mode instead of hardcoding plain mutual.
  - Auto-add enable state is explicit and enabling it should disable auto-broadcast.
- `src/telegram_core/bot/`
  - aiogram admin bot and handlers.
  - Now includes operator wizard flow for single-account broadcast, bulk broadcast, add-members initiation, job-specific refresh surfaces, instant-add path, always-visible refresh on the account list view, a valid-account filter that removes expired sessions from the displayed list, `_ref`-style account detail menus with self-contained callback context, and safe no-op refresh behavior when Telegram reports unchanged content.
  - Selecting an account from the list now also guards against dead sessions: if the saved session is no longer authorized or usable, the bot shows `taddempe ii boskku`, deletes the account permanently, and refreshes the current list view so the number disappears immediately.
  - `Filter Expired` is now a destructive cleanup action rather than a view toggle: it scans for dead sessions using the same `taddempe` logic, deletes them permanently, refreshes the normal account list, and reports the number removed.
  - Account detail now also exposes a destructive `Hapus Chat` flow with one confirmation screen, synchronous execution, and a summary result for delete-all-dialogs using `hapus untuk saya` semantics.
  - Add-members wizard now precomputes `mutual`, `active30`, and `active7` target pools and exposes instant modes for all three.
  - Account menu now includes a legacy-style `Set 2FA (0707)` action with manual old-password prompt when required.
  - Bot admin now exposes `/autobroadcast` to set, preview, and clear the global payload used for automatic mutual broadcast after new-account login success.
  - Bot admin now also exposes `/autoadd` to set, preview, and clear the global target group used for automatic mutual add after new-account login success.
  - `/autoadd` now also exposes a selectable mutual target pool so operators can choose `semua mutual`, `mutual 7hari`, or `mutual 30hari` for post-login automation.
  - Both automation menus now expose `Enable` and `Disable` toggles, and only one of the two automations should be active at a time.
  - Auto-broadcast photo payloads now store both `file_id` and `file_url`; preview in bot prefers `file_id` so Telegram does not need to fetch HTTP media again.
  - `/start` now opens the account list directly, while `/accounts` remains an alias to the same list view.
- `src/telegram_core/templates/` and `src/telegram_core/static/`
  - Web login UI.
  - The login page now uses a mobile-first stacked layout with a compact header, blue hero banner, notice cards, white form shell, floating status card, support card, and dark footer inspired by the latest provided screenshot reference while preserving the HTMX auth flow.
  - Login shell and auth-step copy now use Indonesian text in ASCII-safe form to avoid mojibake or broken character rendering in templates and tests.
  - The old inline status card has been replaced with a floating randomized toast notification driven by a small native JavaScript timer/show-hide loop with initial delay, manual close, and periodic reappearance, so social-proof style messages no longer consume vertical page space.
  - The initial login form now also includes inline frontend validation for name and phone, default dial-code prefix behavior with flag-only visual decoration, and an HTMX-compatible splash/loading overlay before the OTP request is sent.
  - The OTP and 2FA password steps now also show the same style of splash/loading overlay while verification is in progress.
  - A post-auth confirmation card now sits between successful OTP/2FA verification and the final success screen, with readonly summary fields and `Kembali` / `Konfirmasi` actions.
  - The confirmation step now also shows a longer-running splash/finalization overlay before the final success state is rendered.

## Major Subsystems

- Auth and login
- Session persistence and account metadata
- Admin notifications
- Admin bot account menu
- Queue worker and broadcast orchestration
- Upload handling
- Legacy migration boundary from `_ref`

## Working Rules

- Keep the runtime Python-only.
- Keep service code async-first.
- Treat SQLite as the canonical metadata store.
- Store Telethon sessions in `data/sessions/`.
- Store uploads in `data/uploads/`.
- Keep tests in `tests/`.
- Async test teardown now includes a short settle step so `aiosqlite` cleanup finishes before event loop shutdown.
- Do not import from `_ref/`.
- Do not blindly port legacy behavior; migrate intentionally.

## Recommended Implementation Order

1. Keep auth and login flow stable.
2. Extend the existing per-account locking to all Telethon job types.
3. Expand bulk broadcast operator flow and monitoring until it fully mirrors `_ref`.
4. Expand add-member flow with richer group analysis and instant-add option.
5. Add richer pause, resume, and stop semantics for long-running jobs across operator surfaces.
6. Only then consider high-risk legacy behaviors.

## Risk Areas

- Telethon session reuse across services
- Concurrent jobs against the same account
- FloodWait retry behavior
- Reading OTPs from Telegram service chat `777000`
- Queue persistence and resume semantics
- Bot polling startup and shutdown lifecycle
- Accidentally reintroducing `_ref` coupling
- Persisting raw 2FA passwords
- Media payload download and cleanup for queued jobs
- Group entity resolution across private invite links and public usernames

## Migration Notes

Safe migration targets:

- Account listing and admin inspection
- Reset other Telegram authorizations
- Account deletion
- Broadcast target selection, single-account queue execution, single-account bot wizard, bulk backend state machine, and initial bot wizard
- Join-group and add-member workflows with guarded error handling, queued safe-add execution, instant-add support, and initial bot initiation flow

High-risk legacy behaviors:

- Fixed-password 2FA mutation
- Storing raw account passwords
- Copying legacy file-based state logic directly instead of moving it into SQLite

## Next Work

1. Improve bulk progress reporting fidelity to `_ref`
2. Add richer completion and auto-return behavior for single-account broadcast jobs
3. Add API or web monitoring surfaces for queued jobs
4. Expose more queue controls from bot surfaces where safe
5. Optional high-risk legacy features only after explicit approval
