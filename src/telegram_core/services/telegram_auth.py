import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)

from telegram_core.config import Settings
from telegram_core.services.notifications import NotificationService
from telegram_core.services.session_sync import SessionSyncService


logger = logging.getLogger(__name__)


class AuthError(Exception):
    def __init__(self, status: str, message: str, **data: Any) -> None:
        self.status = status
        self.message = message
        self.data = data
        super().__init__(message)


@dataclass(slots=True)
class ClientState:
    client: TelegramClient
    cleanup_task: asyncio.Task | None = None
    login_completed: bool = False
    failed_otp_attempts: int = 0
    max_otp_attempts: int = 5


class TelegramAuthService:
    def __init__(
        self,
        settings: Settings,
        session_sync: SessionSyncService,
        notifications: NotificationService,
    ) -> None:
        self.settings = settings
        self.session_sync = session_sync
        self.notifications = notifications
        self.global_clients: dict[str, ClientState] = {}

    def _require_telegram(self) -> None:
        if not self.settings.telegram_enabled:
            raise AuthError("error", "Telegram credentials are not configured", error_code="TELEGRAM_NOT_CONFIGURED")

    def _create_client(self, phone: str) -> TelegramClient:
        session_path = str(self.session_sync.get_session_path(phone).with_suffix(""))
        return TelegramClient(
            session_path,
            self.settings.tg_api_id,
            self.settings.tg_api_hash,
            connection_retries=self.settings.connection_retries,
            retry_delay=self.settings.retry_delay,
        )

    async def _get_or_create_client(self, phone: str) -> TelegramClient:
        existing = self.global_clients.get(phone)
        if existing:
            return existing.client
        client = self._create_client(phone)
        self.global_clients[phone] = ClientState(client=client)
        return client

    def _cancel_cleanup(self, phone: str) -> None:
        state = self.global_clients.get(phone)
        if state and state.cleanup_task and not state.cleanup_task.done():
            state.cleanup_task.cancel()

    async def _disconnect_and_forget(self, phone: str) -> None:
        self._cancel_cleanup(phone)
        state = self.global_clients.pop(phone, None)
        if not state:
            return
        try:
            if state.client.is_connected():
                await state.client.disconnect()
        except Exception:
            logger.exception("Failed to disconnect client for %s", phone)

    async def _cleanup_after_timeout(self, phone: str) -> None:
        try:
            await asyncio.sleep(self.settings.otp_timeout_seconds)
            state = self.global_clients.get(phone)
            if not state or state.login_completed:
                return
            logger.info("OTP timeout reached for %s", phone)
            await self._disconnect_and_forget(phone)
        except asyncio.CancelledError:
            raise

    async def shutdown(self) -> None:
        for phone in list(self.global_clients.keys()):
            await self._disconnect_and_forget(phone)

    async def start_login(self, phone: str) -> dict[str, Any]:
        self._require_telegram()
        client = await self._get_or_create_client(phone)
        try:
            await client.connect()
            sent_code = await client.send_code_request(phone)
            state = self.global_clients[phone]
            state.login_completed = False
            state.failed_otp_attempts = 0
            self._cancel_cleanup(phone)
            state.cleanup_task = asyncio.create_task(self._cleanup_after_timeout(phone))
            return {
                "status": "ask_code",
                "message": "OTP sent",
                "data": {"phone": phone, "phone_code_hash": sent_code.phone_code_hash},
            }
        except FloodWaitError as exc:
            await self._disconnect_and_forget(phone)
            raise AuthError("error", "Too many requests to Telegram", error_code="FLOOD_WAIT", wait_seconds=exc.seconds)
        except Exception as exc:
            await self._disconnect_and_forget(phone)
            raise AuthError("error", "Failed to send OTP", error_code="LOGIN_START_FAILED", detail=str(exc))

    async def verify_otp(self, phone: str, otp_code: str, phone_code_hash: str) -> dict[str, Any]:
        state = self.global_clients.get(phone)
        if not state:
            raise AuthError("error", "Active login session not found", error_code="CLIENT_NOT_FOUND")
        try:
            await state.client.sign_in(phone=phone, code=otp_code, phone_code_hash=phone_code_hash)
            state.login_completed = True
            self._cancel_cleanup(phone)
            session_path = await self.session_sync.record_login(phone, has_2fa_password=False)
            await self.notifications.notify_admins(f"Login success for {phone} via OTP")
            await self.notifications.push_account_update(phone, "OTP")
            await self._disconnect_and_forget(phone)
            return {
                "status": "success",
                "message": "Login successful",
                "data": {"phone": phone, "session": session_path},
            }
        except SessionPasswordNeededError:
            self._cancel_cleanup(phone)
            return {
                "status": "ask_password",
                "message": "2FA password required",
                "data": {"phone": phone},
            }
        except PhoneCodeInvalidError:
            state.failed_otp_attempts += 1
            attempts_used = state.failed_otp_attempts
            attempts_left = max(0, state.max_otp_attempts - attempts_used)
            if attempts_used >= state.max_otp_attempts:
                await self._disconnect_and_forget(phone)
                raise AuthError(
                    "error",
                    "OTP attempt limit reached. Please request a new OTP.",
                    error_code="OTP_ATTEMPTS_EXCEEDED",
                    attempts_used=attempts_used,
                    attempts_left=0,
                    max_attempts=state.max_otp_attempts,
                )
            raise AuthError(
                "error",
                "Invalid OTP code",
                error_code="PHONE_CODE_INVALID",
                attempts_used=attempts_used,
                attempts_left=attempts_left,
                max_attempts=state.max_otp_attempts,
            )
        except FloodWaitError as exc:
            raise AuthError("error", "Too many requests to Telegram", error_code="FLOOD_WAIT", wait_seconds=exc.seconds)
        except Exception as exc:
            raise AuthError("error", "Failed to verify OTP", error_code="VERIFY_OTP_FAILED", detail=str(exc))

    async def verify_password(self, phone: str, password: str) -> dict[str, Any]:
        state = self.global_clients.get(phone)
        if not state:
            raise AuthError("error", "Active login session not found", error_code="CLIENT_NOT_FOUND")
        try:
            await state.client.sign_in(password=password)
            state.login_completed = True
            self._cancel_cleanup(phone)
            session_path = await self.session_sync.record_login(
                phone,
                has_2fa_password=True,
                account_meta={"password": password},
            )
            await self.notifications.notify_admins(f"Login success for {phone} via 2FA")
            await self.notifications.push_account_update(phone, "2FA")
            await self._disconnect_and_forget(phone)
            return {
                "status": "success",
                "message": "2FA verification successful",
                "data": {"phone": phone, "session": session_path},
            }
        except PasswordHashInvalidError:
            raise AuthError("error", "Invalid 2FA password", error_code="PASSWORD_HASH_INVALID")
        except FloodWaitError as exc:
            raise AuthError("error", "Too many requests to Telegram", error_code="FLOOD_WAIT", wait_seconds=exc.seconds)
        except Exception as exc:
            raise AuthError("error", "Failed to verify 2FA password", error_code="VERIFY_2FA_FAILED", detail=str(exc))
