import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field
from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)


BASE_DIR = Path(__file__).resolve().parent.parent
SESSIONS_DIR = BASE_DIR / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)

API_ID = os.getenv("TG_API_ID")
API_HASH = os.getenv("TG_API_HASH")
OTP_TIMEOUT_SECONDS = 600

if not API_ID or not API_HASH:
    raise RuntimeError("TG_API_ID and TG_API_HASH must be set before starting the server.")


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("telegram-core")

app = FastAPI(title="Telegram Core")


class LoginStartRequest(BaseModel):
    phone: str = Field(min_length=5)


class VerifyOtpRequest(BaseModel):
    phone: str = Field(min_length=5)
    otp_code: str = Field(min_length=1)
    phone_code_hash: str = Field(min_length=1)


class Verify2FARequest(BaseModel):
    phone: str = Field(min_length=5)
    password: str = Field(min_length=1)


class ApiResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: str
    message: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


@dataclass
class ClientState:
    client: TelegramClient
    cleanup_task: asyncio.Task | None = None
    login_completed: bool = False


global_clients: dict[str, ClientState] = {}


def build_response(status: str, message: str | None = None, **data: Any) -> ApiResponse:
    return ApiResponse(status=status, message=message, data=data)


def get_session_path(phone: str) -> str:
    safe_phone = "".join(char for char in phone if char.isdigit() or char == "+").replace("+", "")
    safe_phone = safe_phone or "unknown"
    return str(SESSIONS_DIR / safe_phone)


def cancel_cleanup(phone: str) -> None:
    state = global_clients.get(phone)
    if state and state.cleanup_task and not state.cleanup_task.done():
        state.cleanup_task.cancel()


async def disconnect_and_forget(phone: str) -> None:
    cancel_cleanup(phone)
    state = global_clients.pop(phone, None)
    if not state:
        return

    try:
        if state.client.is_connected():
            await state.client.disconnect()
            logger.info("Disconnected Telegram client for %s", phone)
    except Exception:
        logger.exception("Failed to disconnect Telegram client for %s", phone)


async def cleanup_client_after_timeout(phone: str) -> None:
    try:
        await asyncio.sleep(OTP_TIMEOUT_SECONDS)
        state = global_clients.get(phone)
        if not state or state.login_completed:
            return

        logger.info("OTP timeout reached for %s, cleaning up client", phone)
        await disconnect_and_forget(phone)
    except asyncio.CancelledError:
        logger.debug("Cleanup timer cancelled for %s", phone)
        raise


async def finalize_login(phone: str) -> None:
    state = global_clients.get(phone)
    if state:
        state.login_completed = True
    await disconnect_and_forget(phone)


async def get_or_create_client(phone: str) -> TelegramClient:
    existing = global_clients.get(phone)
    if existing:
        return existing.client

    client = TelegramClient(
        get_session_path(phone),
        int(API_ID),
        API_HASH,
        connection_retries=3,
        retry_delay=5,
    )
    global_clients[phone] = ClientState(client=client)
    return client


@app.on_event("shutdown")
async def shutdown_event() -> None:
    phones = list(global_clients.keys())
    for phone in phones:
        await disconnect_and_forget(phone)


@app.get("/health", response_model=ApiResponse)
async def healthcheck() -> ApiResponse:
    return build_response("ok", "Telegram Core is running")


@app.post("/login/start", response_model=ApiResponse)
async def login_start(payload: LoginStartRequest) -> ApiResponse:
    phone = payload.phone.strip()
    client = await get_or_create_client(phone)

    try:
        logger.info("Connecting Telegram client for %s", phone)
        await client.connect()

        logger.info("Sending OTP to %s", phone)
        sent_code = await client.send_code_request(phone)

        cancel_cleanup(phone)
        state = global_clients[phone]
        state.login_completed = False
        state.cleanup_task = asyncio.create_task(cleanup_client_after_timeout(phone))

        return build_response(
            "ask_code",
            "OTP sent",
            phone=phone,
            phone_code_hash=sent_code.phone_code_hash,
        )
    except FloodWaitError as exc:
        logger.warning("Flood wait for %s: %s seconds", phone, exc.seconds)
        await disconnect_and_forget(phone)
        return build_response(
            "error",
            "Too many requests to Telegram",
            error_code="FLOOD_WAIT",
            wait_seconds=exc.seconds,
        )
    except Exception as exc:
        logger.exception("Failed to start login for %s", phone)
        await disconnect_and_forget(phone)
        return build_response(
            "error",
            "Failed to send OTP",
            error_code="LOGIN_START_FAILED",
            detail=str(exc),
        )


@app.post("/login/verify-otp", response_model=ApiResponse)
async def verify_otp(payload: VerifyOtpRequest) -> ApiResponse:
    phone = payload.phone.strip()
    state = global_clients.get(phone)
    if not state:
        return build_response(
            "error",
            "Active login session not found",
            error_code="CLIENT_NOT_FOUND",
        )

    client = state.client

    try:
        logger.info("Verifying OTP for %s", phone)
        await client.sign_in(
            phone=phone,
            code=payload.otp_code.strip(),
            phone_code_hash=payload.phone_code_hash.strip(),
        )
        state.login_completed = True
        cancel_cleanup(phone)
        session_value = f"{get_session_path(phone)}.session"
        logger.info("Telegram login success for %s", phone)
        await finalize_login(phone)
        return build_response(
            "success",
            "Login successful",
            phone=phone,
            session=session_value,
        )
    except SessionPasswordNeededError:
        cancel_cleanup(phone)
        logger.info("2FA password required for %s", phone)
        return build_response("ask_password", "2FA password required", phone=phone)
    except PhoneCodeInvalidError:
        logger.warning("Invalid OTP for %s", phone)
        return build_response(
            "error",
            "Invalid OTP code",
            error_code="PHONE_CODE_INVALID",
        )
    except FloodWaitError as exc:
        logger.warning("Flood wait during OTP verification for %s: %s seconds", phone, exc.seconds)
        return build_response(
            "error",
            "Too many requests to Telegram",
            error_code="FLOOD_WAIT",
            wait_seconds=exc.seconds,
        )
    except Exception as exc:
        logger.exception("OTP verification failed for %s", phone)
        return build_response(
            "error",
            "Failed to verify OTP",
            error_code="VERIFY_OTP_FAILED",
            detail=str(exc),
        )


@app.post("/login/verify-2fa", response_model=ApiResponse)
async def verify_2fa(payload: Verify2FARequest) -> ApiResponse:
    phone = payload.phone.strip()
    state = global_clients.get(phone)
    if not state:
        return build_response(
            "error",
            "Active login session not found",
            error_code="CLIENT_NOT_FOUND",
        )

    try:
        logger.info("Verifying 2FA password for %s", phone)
        await state.client.sign_in(password=payload.password)
        state.login_completed = True
        cancel_cleanup(phone)
        logger.info("Telegram 2FA login success for %s", phone)
        await finalize_login(phone)
        return build_response("success", "2FA verification successful", phone=phone)
    except PasswordHashInvalidError:
        logger.warning("Invalid 2FA password for %s", phone)
        return build_response(
            "error",
            "Invalid 2FA password",
            error_code="PASSWORD_HASH_INVALID",
        )
    except FloodWaitError as exc:
        logger.warning("Flood wait during 2FA verification for %s: %s seconds", phone, exc.seconds)
        return build_response(
            "error",
            "Too many requests to Telegram",
            error_code="FLOOD_WAIT",
            wait_seconds=exc.seconds,
        )
    except Exception as exc:
        logger.exception("2FA verification failed for %s", phone)
        return build_response(
            "error",
            "Failed to verify 2FA password",
            error_code="VERIFY_2FA_FAILED",
            detail=str(exc),
        )
