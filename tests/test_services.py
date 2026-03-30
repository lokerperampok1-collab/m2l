import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from telethon.errors import FloodWaitError
from telethon import functions

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from telegram_core.config import Settings
from telegram_core.services.add_members import AddMembersService
from telegram_core.services.account_locks import AccountLockManager
from telegram_core.services.account_runtime import AccountRuntimeService, ExpiredAccountError
from telegram_core.services.account_store import AccountStore
from telegram_core.services.broadcasts import BroadcastService
from telegram_core.services.notifications import NotificationService
from telegram_core.services.queue_worker import QueueWorker
from telegram_core.services.session_sync import SessionSyncService
from telegram_core.services.telegram_auth import AuthError, TelegramAuthService


class FakeClient:
    def __init__(self):
        self.connected = False
        self.require_password = False
        self.invalid_otp = False
        self.invalid_password = False
        self.me = SimpleNamespace(first_name="Aseng", last_name="", username="asengboss")

    async def connect(self):
        self.connected = True

    async def send_code_request(self, phone: str):
        class Result:
            phone_code_hash = "fake-hash"
        return Result()

    async def sign_in(self, phone=None, code=None, phone_code_hash=None, password=None):
        from telethon.errors import PasswordHashInvalidError, PhoneCodeInvalidError, SessionPasswordNeededError

        if password is not None and self.invalid_password:
            raise PasswordHashInvalidError(request=None)
        if password is None and self.invalid_otp:
            raise PhoneCodeInvalidError(request=None)
        if password is None and self.require_password:
            raise SessionPasswordNeededError(request=None)
        return True

    async def get_me(self):
        return self.me

    def is_connected(self):
        return self.connected

    async def disconnect(self):
        self.connected = False


def build_settings(tmp_path: Path) -> Settings:
    settings = Settings(base_dir=ROOT, tg_api_id=1, tg_api_hash="hash", otp_timeout_seconds=1)
    settings.data_dir = tmp_path / "data"
    settings.sessions_dir = settings.data_dir / "sessions"
    settings.uploads_dir = settings.data_dir / "uploads"
    settings.runtime_dir = settings.data_dir / "runtime"
    settings.database_path = settings.data_dir / "app.db"
    for path in (settings.data_dir, settings.sessions_dir, settings.uploads_dir, settings.runtime_dir):
        path.mkdir(parents=True, exist_ok=True)
    return settings


@pytest.mark.asyncio
async def test_login_timeout_cleanup(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    assert "+6281" in service.global_clients
    await asyncio.sleep(1.1)
    assert "+6281" not in service.global_clients


@pytest.mark.asyncio
async def test_invalid_otp_handling(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    fake_client.invalid_otp = True
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    with pytest.raises(AuthError) as exc:
        await service.verify_otp("+6281", "00000", "fake-hash")
    assert exc.value.data["error_code"] == "PHONE_CODE_INVALID"
    assert exc.value.data["attempts_used"] == 1
    assert exc.value.data["attempts_left"] == 4
    assert "+6281" in service.global_clients


@pytest.mark.asyncio
async def test_otp_succeeds_before_limit_after_multiple_failures(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    fake_client.invalid_otp = True
    for expected_used in range(1, 5):
        with pytest.raises(AuthError) as exc:
            await service.verify_otp("+6281", "00000", "fake-hash")
        assert exc.value.data["error_code"] == "PHONE_CODE_INVALID"
        assert exc.value.data["attempts_used"] == expected_used
        assert exc.value.data["attempts_left"] == 5 - expected_used
    fake_client.invalid_otp = False
    result = await service.verify_otp("+6281", "12345", "fake-hash")
    assert result["status"] == "success"


@pytest.mark.asyncio
async def test_otp_fifth_failure_forgets_client(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    fake_client.invalid_otp = True
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    for _ in range(4):
        with pytest.raises(AuthError):
            await service.verify_otp("+6281", "00000", "fake-hash")
    with pytest.raises(AuthError) as exc:
        await service.verify_otp("+6281", "00000", "fake-hash")
    assert exc.value.data["error_code"] == "OTP_ATTEMPTS_EXCEEDED"
    assert exc.value.data["attempts_used"] == 5
    assert exc.value.data["attempts_left"] == 0
    assert "+6281" not in service.global_clients


@pytest.mark.asyncio
async def test_start_login_resets_otp_fail_counter(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    service.global_clients["+6281"].failed_otp_attempts = 3
    await service.start_login("+6281")
    assert service.global_clients["+6281"].failed_otp_attempts == 0


class FakeNotifications:
    def __init__(self):
        self.messages: list[str] = []
        self.account_updates: list[tuple[str, str]] = []

    async def notify_admins(self, message: str) -> None:
        self.messages.append(message)

    async def push_account_update(self, phone: str, mode: str) -> None:
        self.account_updates.append((phone, mode))


class FakeBroadcastRunner:
    def __init__(self, result: dict | None = None):
        self.calls: list[str] = []
        self.result = result or {"status": "success", "summary": {"sent": 2, "failed": 0, "skipped": 1, "total": 3}}

    async def run_auto_broadcast(self, phone: str) -> dict:
        self.calls.append(phone)
        return self.result


class FakeAutoAddRunner:
    def __init__(self, result: dict | None = None):
        self.calls: list[str] = []
        self.result = result or {"status": "success", "summary": {"success": 2, "failed": 0, "skipped": 1, "total": 3}}

    async def __call__(self, phone: str) -> dict:
        self.calls.append(phone)
        return self.result


@pytest.mark.asyncio
async def test_verify_otp_new_account_triggers_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    broadcasts = FakeBroadcastRunner()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert broadcasts.calls == ["+6281"]
    assert notifications.messages[0] == "Engkasih tedong bossku, Aseng asengna!!!"
    assert not any("Login success for" in message for message in notifications.messages)
    assert not any("Account login success:" in message for message in notifications.messages)
    assert any("Auto-broadcast mutual selesai" in message for message in notifications.messages)


@pytest.mark.asyncio
async def test_verify_otp_disconnects_before_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client
    order: list[str] = []

    async def fake_disconnect(phone: str) -> None:
        order.append("disconnect")
        service.global_clients.pop(phone, None)

    async def fake_auto(phone: str, is_new_account: bool) -> None:
        order.append("broadcast")

    service._disconnect_and_forget = fake_disconnect
    service._run_auto_broadcast_if_needed = fake_auto

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert order == ["disconnect", "broadcast"]


@pytest.mark.asyncio
async def test_verify_otp_existing_account_does_not_trigger_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    await store.upsert_account("+6281", str(session_path), "active", False)
    notifications = FakeNotifications()
    broadcasts = FakeBroadcastRunner()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert broadcasts.calls == []


@pytest.mark.asyncio
async def test_verify_password_new_account_triggers_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    broadcasts = FakeBroadcastRunner()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_password("+6281", "secret")

    assert response["status"] == "success"
    assert broadcasts.calls == ["+6281"]
    assert notifications.messages[0] == "Engkasih tedong bossku, Aseng asengna!!!"
    assert not notifications.account_updates


@pytest.mark.asyncio
async def test_verify_otp_new_account_triggers_auto_add(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    auto_add = FakeAutoAddRunner()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None, auto_add_runner=auto_add)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert auto_add.calls == ["+6281"]
    assert any("Auto-add selesai" in message for message in notifications.messages)


@pytest.mark.asyncio
async def test_verify_password_new_account_triggers_auto_add(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    auto_add = FakeAutoAddRunner({"status": "queued", "job_id": 7, "group": "@group", "total": 101})
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None, auto_add_runner=auto_add)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_password("+6281", "secret")

    assert response["status"] == "success"
    assert auto_add.calls == ["+6281"]
    assert any("Auto-add queued" in message for message in notifications.messages)


@pytest.mark.asyncio
async def test_verify_otp_skips_auto_broadcast_when_payload_missing(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    broadcasts = FakeBroadcastRunner({"status": "skipped", "reason": "payload_not_configured"})
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert broadcasts.calls == ["+6281"]
    assert notifications.messages[0] == "Engkasih tedong bossku, Aseng asengna!!!"
    assert any("payload belum diatur" in message for message in notifications.messages)


@pytest.mark.asyncio
async def test_verify_otp_skips_auto_add_when_config_missing(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    auto_add = FakeAutoAddRunner({"status": "skipped", "reason": "config belum diatur"})
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None, auto_add_runner=auto_add)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert auto_add.calls == ["+6281"]
    assert any("Auto-add di-skip" in message for message in notifications.messages)


@pytest.mark.asyncio
async def test_verify_otp_sends_single_login_notification_without_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_otp("+6281", "12345", "fake-hash")

    assert response["status"] == "success"
    assert notifications.messages == ["Engkasih tedong bossku, Aseng asengna!!!"]
    assert notifications.account_updates == []


@pytest.mark.asyncio
async def test_verify_password_sends_single_login_notification_without_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = FakeNotifications()
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications, broadcasts=None)
    fake_client = FakeClient()
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_password("+6281", "secret")

    assert response["status"] == "success"
    assert notifications.messages == ["Engkasih tedong bossku, Aseng asengna!!!"]
    assert notifications.account_updates == []


@pytest.mark.asyncio
async def test_verify_password_saves_2fa_password_in_account_meta(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    service = TelegramAuthService(settings, session_sync, notifications)
    fake_client = FakeClient()
    fake_client.require_password = True
    service._create_client = lambda phone: fake_client

    await service.start_login("+6281")
    response = await service.verify_password("+6281", "old-secret")

    meta = await store.get_account_meta("+6281")
    assert response["status"] == "success"
    assert meta["has_2fa_password"] is True
    assert meta["password"] == "old-secret"


@pytest.mark.asyncio
async def test_record_login_preserves_existing_password_meta_on_non_2fa_login(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_sync = SessionSyncService(settings.sessions_dir, store)

    await store.save_account_meta("+6281", {"password": "saved-2fa", "source": "telethon", "has_2fa_password": True})
    await session_sync.record_login("+6281", has_2fa_password=False)

    meta = await store.get_account_meta("+6281")
    assert meta["password"] == "saved-2fa"
    assert meta["has_2fa_password"] is False


@pytest.mark.asyncio
async def test_queue_worker_retries_failed_jobs(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FailingBroadcasts(BroadcastService):
        def __init__(self):
            super().__init__(store, runtime_service=None, locks=locks, settings=settings)

        async def process_job(self, payload):
            raise RuntimeError("boom")

    class NoopAddMembers(AddMembersService):
        def __init__(self):
            pass

        async def process_job(self, payload):
            return None

    worker = QueueWorker(store, FailingBroadcasts(), NoopAddMembers(), poll_seconds=0)
    await store.enqueue_job("broadcast", {"id": 1})
    task = asyncio.create_task(worker._run())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_delete_account_removes_session_and_record(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    await runtime.delete_account("+6281")
    await asyncio.sleep(0.05)

    assert not session_path.exists()
    assert await store.get_account("+6281") is None


@pytest.mark.asyncio
async def test_delete_all_chats_uses_delete_for_me_and_continues_on_failures(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    deleted: list[tuple[str, bool]] = []

    class FakeDialog:
        def __init__(self, name: str):
            self.entity = name

    class FakeClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            return SimpleNamespace(id=1)

        async def delete_dialog(self, entity, revoke=False):
            deleted.append((entity, revoke))
            if entity == "chat-2":
                raise RuntimeError("DELETE_FAILED")

        async def iter_dialogs(self):
            for name in ("chat-1", "chat-2", "chat-3"):
                yield FakeDialog(name)

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    summary = await runtime.delete_all_chats("+6281")

    assert deleted == [("chat-1", False), ("chat-2", False), ("chat-3", False)]
    assert summary["total"] == 3
    assert summary["deleted"] == 2
    assert summary["failed"] == 1
    assert summary["last_error"] == "DELETE_FAILED"


@pytest.mark.asyncio
async def test_delete_all_chats_raises_expired_for_unauthorized_account(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return False

        async def disconnect(self):
            return None

        def is_connected(self):
            return True

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client

    with pytest.raises(ExpiredAccountError):
        await runtime.delete_all_chats("+6281")


@pytest.mark.asyncio
async def test_delete_all_chats_raises_expired_for_auth_key_unregistered(tmp_path: Path):
    from telethon.errors.rpcerrorlist import AuthKeyUnregisteredError

    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            raise AuthKeyUnregisteredError(request=None)

        async def disconnect(self):
            return None

        def is_connected(self):
            return True

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client

    with pytest.raises(ExpiredAccountError):
        await runtime.delete_all_chats("+6281")


@pytest.mark.asyncio
async def test_list_expired_accounts_filters_inaccessible_sessions(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    good_session = settings.sessions_dir / "good.session"
    bad_session = settings.sessions_dir / "bad.session"
    good_session.write_text("session")
    bad_session.write_text("session")
    await store.upsert_account("+111", str(good_session), "active", False)
    await store.upsert_account("+222", str(bad_session), "active", False)

    runtime = AccountRuntimeService(settings, store)

    class GoodClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            return SimpleNamespace(id=1)

    async def fake_get_client(phone: str, session_path: str | None = None):
        if phone == "+111":
            return GoodClient()
        raise RuntimeError("session expired")

    runtime.get_client = fake_get_client
    expired = await runtime.list_expired_accounts()

    assert [account["phone"] for account in expired] == ["+222"]


@pytest.mark.asyncio
async def test_list_valid_accounts_excludes_expired_sessions(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    good_session = settings.sessions_dir / "good.session"
    bad_session = settings.sessions_dir / "bad.session"
    good_session.write_text("session")
    bad_session.write_text("session")
    await store.upsert_account("+111", str(good_session), "active", False)
    await store.upsert_account("+222", str(bad_session), "active", False)

    runtime = AccountRuntimeService(settings, store)

    class GoodClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            return SimpleNamespace(id=1)

    async def fake_get_client(phone: str, session_path: str | None = None):
        if phone == "+111":
            return GoodClient()
        raise RuntimeError("session expired")

    runtime.get_client = fake_get_client
    valid = await runtime.list_valid_accounts()

    assert [account["phone"] for account in valid] == ["+111"]


@pytest.mark.asyncio
async def test_get_client_reconnects_cached_disconnected_client(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class CachedClient:
        def __init__(self):
            self.connected = False
            self.connect_calls = 0

        def is_connected(self):
            return self.connected

        async def connect(self):
            self.connect_calls += 1
            self.connected = True

        async def disconnect(self):
            self.connected = False

    cached = CachedClient()
    runtime._clients["+6281"] = cached

    client = await runtime.get_client("+6281", str(session_path))

    assert client is cached
    assert cached.connect_calls == 1
    assert cached.is_connected() is True


@pytest.mark.asyncio
async def test_get_account_details_stops_when_account_not_authorized(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return False

        async def __call__(self, request):
            raise AssertionError("contacts request should not run when unauthorized")

        async def iter_messages(self, *args, **kwargs):
            raise AssertionError("iter_messages should not run when unauthorized")
            yield

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    details = await runtime.get_account_details("+6281")

    assert details["authorized"] is False
    assert details["contact_count"] is None
    assert details["mutual_count"] is None
    assert details["latest_otp"] is None


@pytest.mark.asyncio
async def test_is_account_expired_when_auth_key_is_unregistered(tmp_path: Path):
    from telethon.errors.rpcerrorlist import AuthKeyUnregisteredError

    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            raise AuthKeyUnregisteredError(request=None)

        def is_connected(self):
            return True

        async def disconnect(self):
            return None

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    expired = await runtime.is_account_expired({"phone": "+6281", "session_path": str(session_path)})

    assert expired is True


@pytest.mark.asyncio
async def test_get_account_details_marks_account_unauthorized_when_auth_key_is_unregistered(tmp_path: Path):
    from telethon.errors.rpcerrorlist import AuthKeyUnregisteredError

    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            raise AuthKeyUnregisteredError(request=None)

        def is_connected(self):
            return True

        async def disconnect(self):
            return None

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    details = await runtime.get_account_details("+6281")

    assert details["authorized"] is False
    assert details["contact_count"] is None
    assert details["mutual_count"] is None
    assert details["latest_otp"] is None


@pytest.mark.asyncio
async def test_get_account_details_includes_saved_2fa_password(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    await store.save_account_meta("+6281", {"password": "old-secret", "source": "telethon", "has_2fa_password": True})
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def is_user_authorized(self):
            return False

        async def disconnect(self):
            return None

        def is_connected(self):
            return False

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    details = await runtime.get_account_details("+6281")

    assert details["two_factor_password"] == "old-secret"
    assert details["authorized"] is False


@pytest.mark.asyncio
async def test_purge_expired_accounts_removes_dead_sessions(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    good_session = settings.sessions_dir / "good.session"
    bad_session = settings.sessions_dir / "bad.session"
    good_session.write_text("session")
    bad_session.write_text("session")
    await store.upsert_account("+111", str(good_session), "active", False)
    await store.upsert_account("+222", str(bad_session), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class GoodClient:
        async def is_user_authorized(self):
            return True

        async def get_me(self):
            return SimpleNamespace(id=1)

    async def fake_get_client(phone: str, session_path: str | None = None):
        if phone == "+111":
            return GoodClient()
        raise RuntimeError("session expired")

    runtime.get_client = fake_get_client
    removed = await runtime.purge_expired_accounts()
    accounts = await store.get_accounts()

    assert removed == 1
    assert [account["phone"] for account in accounts] == ["+111"]


@pytest.mark.asyncio
async def test_get_broadcast_targets_supports_active30(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    now = datetime.now(timezone.utc)
    users = [
        SimpleNamespace(id=1, mutual_contact=True, bot=False, deleted=False, status=SimpleNamespace(was_online=now - timedelta(days=5))),
        SimpleNamespace(id=2, mutual_contact=True, bot=False, deleted=False, status=SimpleNamespace(was_online=now - timedelta(days=20))),
        SimpleNamespace(id=3, mutual_contact=True, bot=False, deleted=False, status=SimpleNamespace(was_online=now - timedelta(days=40))),
        SimpleNamespace(id=4, mutual_contact=False, bot=False, deleted=False, status=SimpleNamespace(was_online=now - timedelta(days=2))),
    ]

    class FakeClient:
        async def __call__(self, request):
            return SimpleNamespace(users=users)

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    targets = await runtime.get_broadcast_targets("+6281", "active30")

    assert [target["id"] for target in targets] == [1, 2]


@pytest.mark.asyncio
async def test_get_bulk_targets_only_returns_mutual_contacts(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    users = [
        SimpleNamespace(id=1, mutual_contact=True, bot=False, deleted=False),
        SimpleNamespace(id=2, mutual_contact=False, bot=False, deleted=False),
        SimpleNamespace(id=3, mutual_contact=True, bot=False, deleted=False),
        SimpleNamespace(id=4, mutual_contact=True, bot=True, deleted=False),
        SimpleNamespace(id=5, mutual_contact=True, bot=False, deleted=True),
    ]

    class FakeClient:
        async def __call__(self, request):
            return SimpleNamespace(users=users)

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    targets = await runtime.get_bulk_targets("+6281")

    assert [target["id"] for target in targets] == [1, 3]


@pytest.mark.asyncio
async def test_resolve_group_entity_requires_private_invite_to_be_joined(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def __call__(self, request):
            if isinstance(request, functions.messages.CheckChatInviteRequest):
                return SimpleNamespace()
            if isinstance(request, functions.messages.ImportChatInviteRequest):
                return SimpleNamespace()
            raise AssertionError(f"Unexpected request: {request}")

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client

    with pytest.raises(ValueError, match="Gagal join grup dari private invite link"):
        await runtime.resolve_group_entity("+6281", "https://t.me/+abc123")


@pytest.mark.asyncio
async def test_instant_add_members_waits_on_floodwait_and_skips_current_user(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    attempted: list[int] = []
    slept: list[int] = []
    reconnects: list[str] = []

    async def fake_add_member(phone: str, group_ref: str, user_id: int, group_entity=None) -> None:
        attempted.append(user_id)
        if user_id == 2:
            raise FloodWaitError(request=None, capture=3)
        if user_id == 3:
            raise RuntimeError("USER_PRIVACY_RESTRICTED")

    async def fake_sleep(seconds: int) -> None:
        slept.append(seconds)

    async def fake_reconnect(phone: str) -> None:
        reconnects.append(phone)

    async def fake_resolve_group(phone: str, group_ref: str):
        return object()

    runtime.add_member_to_group = fake_add_member
    runtime.resolve_group_entity = fake_resolve_group
    runtime._sleep = fake_sleep
    runtime.reconnect = fake_reconnect

    result = await runtime.instant_add_members("+6281", "@group", [1, 2, 3, 4])

    assert attempted == [1, 2, 3, 4]
    assert slept == [8]
    assert reconnects == ["+6281"]
    assert result == {"success": 2, "skipped": 1, "failed": 1}


@pytest.mark.asyncio
async def test_instant_add_members_resolves_group_once(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    resolved: list[str] = []
    reused_entities: list[object] = []
    group_entity = object()

    async def fake_resolve_group(phone: str, group_ref: str):
        resolved.append(group_ref)
        return group_entity

    async def fake_add_member(phone: str, group_ref: str, user_id: int, group_entity=None) -> None:
        reused_entities.append(group_entity)

    runtime.resolve_group_entity = fake_resolve_group
    runtime.add_member_to_group = fake_add_member

    result = await runtime.instant_add_members("+6281", "https://t.me/+abc", [1, 2, 3])

    assert resolved == ["https://t.me/+abc"]
    assert reused_entities == [group_entity, group_entity, group_entity]
    assert result == {"success": 3, "skipped": 0, "failed": 0}


@pytest.mark.asyncio
async def test_set_2fa_0707_succeeds_and_saves_password_meta(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def __call__(self, request):
            return SimpleNamespace(has_password=False)

        async def edit_2fa(self, current_password=None, new_password=None, hint=""):
            assert current_password is None
            assert new_password == "0707"
            assert hint == "PASSOBIS OKKOE NURE"
            return True

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    result = await runtime.set_2fa_0707("+6281")

    account = await store.get_account("+6281")
    meta = await store.get_account_meta("+6281")
    assert result == {"success": True}
    assert account["has_2fa_password"] == 1
    assert meta["password"] == "0707"


@pytest.mark.asyncio
async def test_set_2fa_0707_requests_old_password_when_missing(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    session_path = settings.sessions_dir / "6281.session"
    session_path.write_text("session")
    await store.upsert_account("+6281", str(session_path), "active", False)
    runtime = AccountRuntimeService(settings, store)

    class FakeClient:
        async def __call__(self, request):
            return SimpleNamespace(has_password=True)

    async def fake_get_client(phone: str, session_path: str | None = None):
        return FakeClient()

    runtime.get_client = fake_get_client
    result = await runtime.set_2fa_0707("+6281")

    assert result["success"] is False
    assert result["needs_current_password"] is True


@pytest.mark.asyncio
async def test_account_lock_manager_blocks_parallel_access():
    locks = AccountLockManager()
    assert await locks.acquire("+6281", {"job": 1}) is True
    assert await locks.acquire("+6281", {"job": 2}) is False
    await locks.release("+6281")
    assert await locks.acquire("+6281", {"job": 3}) is True


@pytest.mark.asyncio
async def test_broadcast_process_updates_summary(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def get_broadcast_targets(self, phone: str, mode: str = "mutual"):
            return [{"id": 1}, {"id": 2}]

        async def send_broadcast(self, phone: str, target: dict, payload: dict):
            if target["id"] == 2:
                raise RuntimeError("USER_PRIVACY_RESTRICTED")

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    job_id = await service.create_job({"phone": "+6281", "type": "text", "text": "hello", "target_mode": "mutual"})

    await service.process_job({"broadcast_job_id": job_id})

    job = await store.get_broadcast_job(job_id)
    assert job["status"] == "done"
    assert job["result_summary"]["sent"] == 1
    assert job["result_summary"]["skipped"] == 1
    assert job["result_summary"]["total"] == 2
    assert job["result_summary"]["current"] == 2
    assert job["result_summary"]["state"] == "DONE"


@pytest.mark.asyncio
async def test_bulk_job_rejects_second_active_bulk_job(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def get_bulk_targets(self, phone: str, limit=None):
            return []

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    await service.create_bulk_job({"phones": ["+1"], "payload": {"type": "text", "text": "x"}})
    with pytest.raises(RuntimeError):
        await service.create_bulk_job({"phones": ["+2"], "payload": {"type": "text", "text": "y"}})


@pytest.mark.asyncio
async def test_create_bulk_job_forces_mutual_target_mode(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def get_bulk_targets(self, phone: str, limit=None):
            return []

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    job_id = await service.create_bulk_job({"phones": ["+1"], "payload": {"type": "text", "text": "x", "target_mode": "all"}})
    job = await store.get_bulk_job(job_id)

    assert job["payload"]["target_mode"] == "mutual"


@pytest.mark.asyncio
async def test_auto_broadcast_payload_can_be_saved_and_cleared(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        pass

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    payload = {"type": "text", "text": "hello", "updated_by": 1}
    await service.set_auto_broadcast_payload(payload)
    stored = await service.get_auto_broadcast_payload()
    assert stored["type"] == "text"
    assert stored["text"] == "hello"
    assert stored["enabled"] is False
    await service.clear_auto_broadcast_payload()
    assert await service.get_auto_broadcast_payload() is None


@pytest.mark.asyncio
async def test_run_auto_broadcast_does_not_enqueue_queue_job(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def get_broadcast_targets(self, phone: str, mode: str = "mutual"):
            return [{"id": 1}]

        async def send_broadcast(self, phone: str, target: dict, payload: dict):
            return None

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    await service.set_auto_broadcast_payload({"type": "text", "text": "hello"})
    await service.set_auto_broadcast_enabled(True)

    result = await service.run_auto_broadcast("+6281")
    queued = await store.claim_next_job()

    assert result["status"] == "success"
    assert queued is None


@pytest.mark.asyncio
async def test_bulk_job_processes_accounts_sequentially(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()
    order: list[str] = []

    class FakeRuntime:
        async def get_bulk_targets(self, phone: str, limit=None):
            return [{"id": 1}]

        async def send_broadcast(self, phone: str, target: dict, payload: dict):
            order.append(f"send:{phone}")

        async def disconnect(self, phone: str):
            order.append(f"disconnect:{phone}")

    service = BroadcastService(store, FakeRuntime(), locks, settings)
    job_id = await service.create_bulk_job(
        {"phones": ["+1", "+2"], "payload": {"type": "text", "text": "hello"}, "delay_ms": 0}
    )
    await service.process_bulk_job({"bulk_job_id": job_id})
    assert order == ["send:+1", "disconnect:+1", "send:+2", "disconnect:+2"]


@pytest.mark.asyncio
async def test_add_members_job_updates_summary(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def add_member_to_group(self, phone: str, group: str, user_id: int):
            if user_id == 2:
                raise RuntimeError("USER_PRIVACY_RESTRICTED")

        async def reconnect(self, phone: str):
            return None

    service = AddMembersService(store, FakeRuntime(), locks)
    job_id = await service.create_job({"phone": "+1", "group": "@group", "users": [1, 2, 3]})
    await service.process_job({"add_member_job_id": job_id})
    job = await store.get_add_member_job(job_id)
    assert job["status"] == "done"
    assert job["result_summary"]["success"] == 2
    assert job["result_summary"]["skipped"] == 1


@pytest.mark.asyncio
async def test_store_lists_recent_jobs(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])

    broadcast_id = await store.create_broadcast_job({"phone": "+1", "type": "text", "text": "hello", "target_mode": "mutual"})
    bulk_id = await store.create_bulk_job({"phones": ["+1"], "payload": {"type": "text", "text": "x"}})
    add_id = await store.create_add_member_job({"phone": "+1", "group": "@group", "users": [1, 2]})

    broadcast_jobs = await store.list_recent_broadcast_jobs()
    bulk_jobs = await store.list_recent_bulk_jobs()
    add_jobs = await store.list_recent_add_member_jobs()

    assert broadcast_jobs[0]["id"] == broadcast_id
    assert bulk_jobs[0]["id"] == bulk_id
    assert add_jobs[0]["id"] == add_id
    assert (await store.get_latest_add_member_job("+1"))["id"] == add_id


@pytest.mark.asyncio
async def test_auto_add_config_can_be_saved_and_cleared(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        pass

    service = AddMembersService(store, FakeRuntime(), locks)
    config = await service.set_auto_add_config("@group", 1)
    assert config["group_ref"] == "@group"
    assert config["target_mode"] == "mutual"
    stored = await service.get_auto_add_config()
    assert stored["group_ref"] == "@group"
    assert stored["enabled"] is False
    assert stored["target_mode"] == "mutual"
    await service.clear_auto_add_config()
    assert await service.get_auto_add_config() is None


@pytest.mark.asyncio
async def test_run_auto_add_uses_instant_for_100_or_less(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        def __init__(self):
            self.instant_calls = []
            self.joined = []

        async def resolve_group_entity(self, phone: str, group_ref: str):
            self.joined.append((phone, group_ref))
            return object()

        async def get_broadcast_targets(self, phone: str, mode: str = "mutual"):
            assert mode == "active7"
            return [{"id": idx} for idx in range(1, 101)]

        async def instant_add_members(self, phone: str, group_ref: str, user_ids: list[int]):
            self.instant_calls.append((phone, group_ref, list(user_ids)))
            return {"success": 90, "skipped": 5, "failed": 5}

    runtime = FakeRuntime()
    service = AddMembersService(store, runtime, locks)
    await service.set_auto_add_config("@group", 1, "active7")
    await service.set_auto_add_enabled(True)

    result = await service.run_auto_add("+6281")

    assert result["status"] == "success"
    assert result["mode"] == "instant"
    assert result["target_mode"] == "active7"
    assert result["target_label"] == "mutual 7hari"
    assert result["summary"]["total"] == 100
    assert len(runtime.instant_calls) == 1


@pytest.mark.asyncio
async def test_run_auto_add_queues_when_over_100(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        async def resolve_group_entity(self, phone: str, group_ref: str):
            return object()

        async def get_broadcast_targets(self, phone: str, mode: str = "mutual"):
            assert mode == "active30"
            return [{"id": idx} for idx in range(1, 102)]

        async def instant_add_members(self, phone: str, group_ref: str, user_ids: list[int]):
            raise AssertionError("instant_add_members should not be used for >100 users")

    service = AddMembersService(store, FakeRuntime(), locks)
    await service.set_auto_add_config("@group", 1, "active30")
    await service.set_auto_add_enabled(True)

    result = await service.run_auto_add("+6281")
    job = await store.get_add_member_job(result["job_id"])

    assert result["status"] == "queued"
    assert result["mode"] == "queue"
    assert result["target_mode"] == "active30"
    assert result["target_label"] == "mutual 30hari"
    assert result["total"] == 101
    assert job["payload"]["phone"] == "+6281"
    assert job["payload"]["group"] == "@group"
    assert len(job["payload"]["users"]) == 101


@pytest.mark.asyncio
async def test_enabling_auto_add_disables_auto_broadcast(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        pass

    broadcasts = BroadcastService(store, FakeRuntime(), locks, settings)
    add_members = AddMembersService(store, FakeRuntime(), locks)

    await broadcasts.set_auto_broadcast_payload({"type": "text", "text": "hello"})
    await broadcasts.set_auto_broadcast_enabled(True)
    await add_members.set_auto_add_config("@group", 1)
    await add_members.set_auto_add_enabled(True)

    assert await add_members.is_auto_add_enabled() is True
    assert await broadcasts.is_auto_broadcast_enabled() is False


@pytest.mark.asyncio
async def test_enabling_auto_broadcast_disables_auto_add(tmp_path: Path):
    settings = build_settings(tmp_path)
    store = AccountStore(settings.database_path)
    await store.initialize([])
    locks = AccountLockManager()

    class FakeRuntime:
        pass

    broadcasts = BroadcastService(store, FakeRuntime(), locks, settings)
    add_members = AddMembersService(store, FakeRuntime(), locks)

    await add_members.set_auto_add_config("@group", 1)
    await add_members.set_auto_add_enabled(True)
    await broadcasts.set_auto_broadcast_payload({"type": "text", "text": "hello"})
    await broadcasts.set_auto_broadcast_enabled(True)

    assert await broadcasts.is_auto_broadcast_enabled() is True
    assert await add_members.is_auto_add_enabled() is False
