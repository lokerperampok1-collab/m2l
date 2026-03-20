# Telegram Core Rebuild

Single-runtime Python platform for Telegram auth, web login, admin bot, uploads, broadcast jobs, and queue processing.

## Structure

- `_ref/`: archived legacy project, reference only
- `src/telegram_core/`: new FastAPI + Telethon + aiogram runtime
- `data/`: SQLite database, Telethon sessions, uploads, and runtime files
- `tests/`: API and service smoke tests

## Run

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set PYTHONPATH=E:\WebP\src
uvicorn telegram_core.main:app --host 0.0.0.0 --port 8000
```

## Routes

- `GET /login`
- `POST /login/start`
- `POST /login/otp`
- `POST /login/password`
- `POST /api/login/start`
- `POST /api/login/verify-otp`
- `POST /api/login/verify-2fa`

All JSON responses use:

```json
{
  "status": "success | error | ask_code | ask_password",
  "message": "Human readable message",
  "data": {}
}
```

## Notes

- Telethon session files are stored in `data/sessions/`.
- SQLite database is stored in `data/app.db`.
- `_ref/` is archived only and is not imported by the new runtime.
