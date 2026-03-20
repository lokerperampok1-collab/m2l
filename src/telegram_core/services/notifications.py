import logging

from aiogram import Bot

from telegram_core.config import Settings


logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._bot: Bot | None = Bot(settings.bot_token) if settings.bot_enabled else None

    async def notify_admins(self, message: str) -> None:
        if not self._bot or not self.settings.admin_ids:
            return
        for admin_id in self.settings.admin_ids:
            try:
                await self._bot.send_message(admin_id, message)
            except Exception:
                logger.exception("Failed to notify admin %s", admin_id)

    async def push_account_update(self, phone: str, mode: str) -> None:
        await self.notify_admins(f"Account login success: {phone} via {mode}")

    async def close(self) -> None:
        if self._bot:
            await self._bot.session.close()
