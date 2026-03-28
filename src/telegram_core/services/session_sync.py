from pathlib import Path

from telegram_core.services.account_store import AccountStore


class SessionSyncService:
    def __init__(self, sessions_dir: Path, store: AccountStore) -> None:
        self.sessions_dir = sessions_dir
        self.store = store
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

    def get_session_path(self, phone: str) -> Path:
        safe_phone = "".join(char for char in phone if char.isdigit()) or "unknown"
        return self.sessions_dir / f"{safe_phone}.session"

    async def record_login(
        self,
        phone: str,
        has_2fa_password: bool,
        *,
        account_meta: dict | None = None,
    ) -> str:
        session_path = str(self.get_session_path(phone))
        await self.store.upsert_account(
            phone=phone,
            session_path=session_path,
            status="active",
            has_2fa_password=has_2fa_password,
        )
        meta = await self.store.get_account_meta(phone)
        meta.update(
            {
                "source": "telethon",
                "has_2fa_password": has_2fa_password,
            }
        )
        if account_meta:
            meta.update(account_meta)
        await self.store.save_account_meta(
            phone,
            meta,
        )
        return session_path
