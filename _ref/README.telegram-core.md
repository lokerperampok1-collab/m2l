# Telegram Core

Backend API untuk alur login Telegram berbasis FastAPI + Telethon (MTProto), dirancang agar mudah diintegrasikan dengan portal web Node.js melalui Axios.

## Requirements

- Python 3.10+
- Telegram `api_id` dan `api_hash` dari [my.telegram.org](https://my.telegram.org)

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Set environment variable berikut sebelum menjalankan server:

- `TG_API_ID`
- `TG_API_HASH`
- `LOG_LEVEL` opsional

## Run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Session Telethon akan disimpan otomatis di folder `./sessions/`.

## API Contract

Semua endpoint mengembalikan JSON dengan bentuk konsisten:

```json
{
  "status": "success | error | ask_code | ask_password | ok",
  "message": "Human readable message",
  "data": {}
}
```

### `POST /login/start`

Request:

```json
{
  "phone": "+628123456789"
}
```

Response sukses:

```json
{
  "status": "ask_code",
  "message": "OTP sent",
  "data": {
    "phone": "+628123456789",
    "phone_code_hash": "..."
  }
}
```

### `POST /login/verify-otp`

Request:

```json
{
  "phone": "+628123456789",
  "otp_code": "12345",
  "phone_code_hash": "..."
}
```

Response sukses:

```json
{
  "status": "success",
  "message": "Login successful",
  "data": {
    "phone": "+628123456789",
    "session": "sessions/628123456789.session"
  }
}
```

Jika Telegram meminta 2FA:

```json
{
  "status": "ask_password",
  "message": "2FA password required",
  "data": {
    "phone": "+628123456789"
  }
}
```

### `POST /login/verify-2fa`

Request:

```json
{
  "phone": "+628123456789",
  "password": "your-2fa-password"
}
```

Response sukses:

```json
{
  "status": "success",
  "message": "2FA verification successful",
  "data": {
    "phone": "+628123456789"
  }
}
```

## Notes

- Client aktif disimpan di memory menggunakan nomor telepon sebagai key.
- Jika OTP tidak diverifikasi dalam 10 menit, client akan di-disconnect otomatis dan state dihapus dari memory.
- Error `FloodWaitError`, `PhoneCodeInvalidError`, dan `PasswordHashInvalidError` sudah ditangani dengan response JSON yang stabil.
