# Repo Agents

Use subagents with narrow ownership. Keep write scopes disjoint whenever possible.

## Coordination Order

1. `migration-analyst`
2. implementation agent for the subsystem
3. `test-hardening`

Do not skip the migration analysis step when porting behavior from `_ref/`.

## Agent Roles

### `auth-api`

Owns:

- `src/telegram_core/api/auth.py`
- `src/telegram_core/web/routes.py`
- `src/telegram_core/services/telegram_auth.py`
- `src/telegram_core/config.py`
- login templates under `src/telegram_core/templates/`

Responsibilities:

- OTP and 2FA flow
- JSON response contract stability
- HTMX login UX
- auth-related error propagation
- bounded OTP retry handling and lockout/reset behavior per active session
- automatic web OTP restart flow after retry exhaustion
- persistence of verified 2FA passwords into account metadata for downstream legacy-compatible actions
- env-loading behavior for auth/web startup
- auto-broadcast trigger semantics for newly added accounts after login success
- auto-add trigger semantics for newly added accounts after login success
- mutual exclusion between auto-broadcast and auto-add enable states
- auth-client teardown ordering before post-login auto-broadcast side effects
- single-shot login success notification semantics using authenticated Telegram profile names

Expected outputs:

- API route changes
- shared auth service changes
- UI changes for login flow
- auth regression tests

### `test-hardening`

Owns:

- `tests/`

Responsibilities:

- teardown stability
- async resource cleanup
- warning-free test runs where feasible
- regression coverage for env loading and startup behavior

### `telethon-runtime`

Owns:

- `src/telegram_core/services/account_runtime.py`
- `src/telegram_core/services/session_sync.py`

Responsibilities:

- saved-session client lifecycle
- contact stats
- OTP extraction from `777000`
- reset authorizations
- delete account
- expired-session detection
- future join-group and add-member logic
- contact-mode filtering for mutual, active7, and active30
- instant add FloodWait continuation semantics
- instant add group-entity reuse so join/import is not repeated per user
- strict group-join gating so operator flows do not continue before join actually succeeds
- legacy-compatible 2FA reset-to-0707 flow and password metadata usage

Expected outputs:

- Telethon runtime operations
- session safety improvements
- runtime-focused tests

### `bot-admin`

Owns:

- `src/telegram_core/bot/admin_bot.py`
- `src/telegram_core/bot/handlers/`

Responsibilities:

- admin-only operator flows
- account menus
- pagination
- callback actions
- operator UX in Telegram
- wizard state transitions and text-input handling
- operator monitoring/status views
- single-account broadcast wizard parity with `_ref`
- add-members progress/detail parity with `_ref`
- account-detail action layout consistency
- account-list refresh visibility consistency
- account-list valid-only filter behavior when expired sessions are excluded
- `_ref`-style account-detail menu parity
- durable detail-menu callback context across restarts/messages
- safe bot message refresh behavior for unchanged content
- add-members wizard target-pool analysis for mutual, active30, and active7
- instant add mode wiring and operator summaries
- account-menu 2FA action and manual old-password operator flow
- auto-broadcast payload operator menu and content capture flow
- auto-add target-group operator menu and content capture flow
- enable and disable toggles for `/autobroadcast` and `/autoadd`
- bot-side preview behavior for stored auto-broadcast photo payloads
- `/start` account-list entry behavior and `/accounts` alias compatibility

Expected outputs:

- bot handlers
- callback flows
- admin guardrails
- bot behavior tests
- wizard-state regression coverage
- operator-status regression coverage

### `queue-broadcast`

Owns:

- `src/telegram_core/services/queue_worker.py`
- `src/telegram_core/services/broadcasts.py`
- queue-related schema changes in `src/telegram_core/services/account_store.py`

Responsibilities:

- per-account locks
- queued execution
- retries
- stop, pause, resume semantics
- sent, skipped, failed counters
- future bulk orchestration
- media payload preparation and cleanup
- single-account broadcast progress persistence for bot refresh surfaces
- add-members progress persistence for bot refresh surfaces
- global auto-broadcast payload persistence
- global auto-add target-group persistence
- instant persisted mutual broadcast execution for newly added accounts
- threshold-based post-login mutual add execution with instant-or-queue selection
- no-enqueue semantics for instant auto-broadcast runs to avoid duplicate queue processing
- explicit enable or disable state for both automations with cross-disable behavior

Expected outputs:

- queue execution logic
- broadcast state handling
- queue tests
- lock-safety guarantees
- bulk singleton-state handling
- add-members queue handling

### `storage-data`

Owns:

- `src/telegram_core/services/account_store.py`
- `data/` persistence conventions

Responsibilities:

- schema evolution
- persistence rules
- cleanup semantics
- job and account metadata integrity

Expected outputs:

- schema changes
- store/query changes
- persistence tests

### `migration-analyst`

Owns:

- read-only exploration of `_ref/`

Responsibilities:

- identify concrete legacy behavior worth migrating
- separate safe migrations from risky ones
- map old file-based flows into Python service boundaries

Expected outputs:

- concise migration notes
- source file references in `_ref/`
- explicit risk callouts

### `test-hardening`

Owns:

- `tests/`

Responsibilities:

- expand coverage for auth
- expand coverage for bot callbacks
- validate queue semantics
- validate shutdown behavior and cleanup

Expected outputs:

- focused regression tests
- fixtures and fakes
- failure-mode coverage

## Do Not Do

- Do not import from `_ref/`.
- Do not persist raw OTP codes.
- Do not persist raw 2FA passwords.
- Do not run concurrent Telethon jobs on one account without locks.
- Do not bypass `account_store.py` for durable metadata.
- Do not reintroduce Node runtime dependencies into the active app.

## Current Priority

1. Improve bot/admin parity for bulk progress views
2. Expose pause, resume, stop, and status through operator surfaces cleanly
3. Add monitoring/status surfaces for queued jobs beyond bot
4. Add auto-refresh or completion surfacing for single-account broadcast jobs
5. Optional risky legacy features only with explicit approval
