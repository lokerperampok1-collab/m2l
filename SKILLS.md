# Repo Skills

This repository is now a Python-only runtime. The active application lives under `src/telegram_core`. Everything in `_ref/` is archived legacy code and reference material only.

## Active Architecture

- `src/telegram_core/main.py`
  - App composition root.
  - Wires FastAPI, Jinja2 templates, static files, SQLite store, Telethon auth service, account runtime service, queue worker, and aiogram admin bot.
- `src/telegram_core/api/auth.py`
  - Stable JSON auth endpoints.
  - Must preserve the login response contract.
- `src/telegram_core/web/routes.py`
  - HTMX/Jinja2 login flow.
  - HTML routes must call the same service layer as the JSON API.
  - On OTP retry exhaustion, the web flow now auto-starts a new OTP request and re-renders the OTP form with a fresh hash.
- `src/telegram_core/services/telegram_auth.py`
  - OTP send, OTP verify, 2FA verify, active in-memory clients, timeout cleanup.
  - OTP verify now supports bounded retry attempts per active login session for both API and web flow.
- `src/telegram_core/services/account_runtime.py`
  - Post-login account operations from saved Telethon sessions.
  - Runtime account inspection, reset authorizations, delete account, expired-session detection, and future join/add-member logic.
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
- `src/telegram_core/services/add_members.py`
  - Queued safe add-members execution.
  - Reuses per-account locks and persists job progress in SQLite.
  - Add-members progress summaries now include account, group, counters, current user, and note fields for bot refresh surfaces.
- `src/telegram_core/bot/`
  - aiogram admin bot and handlers.
  - Now includes operator wizard flow for single-account broadcast, bulk broadcast, add-members initiation, job-specific refresh surfaces, instant-add path, grouped top-row navigation actions in account detail views, always-visible refresh on the account list view, and an expired-account filter toggle.
- `src/telegram_core/templates/` and `src/telegram_core/static/`
  - Web login UI.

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
