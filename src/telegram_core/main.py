import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from telegram_core.api.auth import router as auth_router
from telegram_core.bot.admin_bot import AdminBotRunner
from telegram_core.config import Settings, load_settings
from telegram_core.services.add_members import AddMembersService
from telegram_core.services.account_locks import AccountLockManager
from telegram_core.services.account_runtime import AccountRuntimeService
from telegram_core.services.account_store import AccountStore
from telegram_core.services.broadcasts import BroadcastService
from telegram_core.services.notifications import NotificationService
from telegram_core.services.queue_worker import QueueWorker
from telegram_core.services.session_sync import SessionSyncService
from telegram_core.services.telegram_auth import TelegramAuthService
from telegram_core.services.uploads import UploadService
from telegram_core.web.routes import router as web_router


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = AccountStore(settings.database_path)
    locks = AccountLockManager()
    runtime_service = AccountRuntimeService(settings, store)
    notifications = NotificationService(settings)
    session_sync = SessionSyncService(settings.sessions_dir, store)
    broadcasts = BroadcastService(store, runtime_service, locks, settings)
    uploads = UploadService(settings.uploads_dir, store)
    add_members = AddMembersService(store, runtime_service, locks)
    auth_service = TelegramAuthService(
        settings,
        session_sync,
        notifications,
        broadcasts,
        auto_add_runner=add_members.run_auto_add,
    )
    queue_worker = QueueWorker(store, broadcasts, add_members, poll_seconds=settings.queue_poll_seconds)
    admin_bot = AdminBotRunner(settings, store, runtime_service, broadcasts, add_members)
    templates = Jinja2Templates(directory=str(settings.base_dir / "src" / "telegram_core" / "templates"))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await store.initialize(settings.admin_ids)
        await queue_worker.start()
        await admin_bot.start()
        try:
            yield
        finally:
            await admin_bot.stop()
            await queue_worker.stop()
            await auth_service.shutdown()
            await runtime_service.shutdown()
            await notifications.close()

    app = FastAPI(title=settings.app_name, debug=settings.debug, lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.state.notifications = notifications
    app.state.auth_service = auth_service
    app.state.runtime_service = runtime_service
    app.state.account_locks = locks
    app.state.uploads = uploads
    app.state.broadcasts = broadcasts
    app.state.add_members = add_members
    app.state.queue_worker = queue_worker
    app.state.admin_bot = admin_bot
    app.state.templates = templates
    app.include_router(auth_router)
    app.include_router(web_router)
    app.mount("/static", StaticFiles(directory=str(settings.base_dir / "src" / "telegram_core" / "static")), name="static")
    return app


app = create_app()
