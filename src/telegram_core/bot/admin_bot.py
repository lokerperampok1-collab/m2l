import asyncio

from aiogram import Bot, Dispatcher

from telegram_core.bot.handlers.start import router as start_router
from telegram_core.config import Settings
from telegram_core.services.add_members import AddMembersService
from telegram_core.services.admin_state import AdminStateStore
from telegram_core.services.account_runtime import AccountRuntimeService
from telegram_core.services.account_store import AccountStore
from telegram_core.services.broadcasts import BroadcastService


class AdminBotRunner:
    def __init__(
        self,
        settings: Settings,
        store: AccountStore,
        runtime_service: AccountRuntimeService,
        broadcasts: BroadcastService,
        add_members: AddMembersService,
    ) -> None:
        self.settings = settings
        self.store = store
        self.runtime_service = runtime_service
        self.broadcasts = broadcasts
        self.add_members = add_members
        self.state_store = AdminStateStore()
        self._bot: Bot | None = None
        self._dispatcher: Dispatcher | None = None
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if not self.settings.bot_enabled or self._task:
            return
        self._bot = Bot(self.settings.bot_token)
        self._dispatcher = Dispatcher()
        self._dispatcher["store"] = self.store
        self._dispatcher["runtime_service"] = self.runtime_service
        self._dispatcher["broadcasts"] = self.broadcasts
        self._dispatcher["add_members"] = self.add_members
        self._dispatcher["admin_state"] = self.state_store
        self._dispatcher["admin_ids"] = set(self.settings.admin_ids)
        self._dispatcher.include_router(start_router)
        self._task = asyncio.create_task(self._dispatcher.start_polling(self._bot), name="admin-bot")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._bot:
            await self._bot.session.close()
