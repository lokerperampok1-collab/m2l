import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from telethon import TelegramClient, functions, types

from telegram_core.config import Settings
from telegram_core.services.account_store import AccountStore


logger = logging.getLogger(__name__)
OTP_PATTERN = re.compile(r"\b(\d{5,6})\b")


class AccountRuntimeService:
    def __init__(self, settings: Settings, store: AccountStore) -> None:
        self.settings = settings
        self.store = store
        self._clients: dict[str, TelegramClient] = {}

    async def shutdown(self) -> None:
        for phone in list(self._clients.keys()):
            await self.disconnect(phone)

    async def list_accounts(self) -> list[dict[str, Any]]:
        return await self.store.get_accounts()

    async def list_expired_accounts(self) -> list[dict[str, Any]]:
        accounts = await self.store.get_accounts()
        expired: list[dict[str, Any]] = []
        for account in accounts:
            if await self.is_account_expired(account):
                expired.append(account)
        return expired

    async def is_account_expired(self, account: dict[str, Any]) -> bool:
        session_path = Path(account["session_path"])
        if not session_path.exists():
            return True
        if not self.settings.telegram_enabled:
            return False
        phone = account["phone"]
        try:
            client = await self.get_client(phone, account["session_path"])
            authorized = await client.is_user_authorized()
            return not authorized
        except Exception:
            logger.exception("Failed to access account session for %s", phone)
            return True

    async def get_account_details(self, phone: str) -> dict[str, Any]:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")

        details = {
            **account,
            "session_exists": Path(account["session_path"]).exists(),
            "contact_count": None,
            "latest_otp": None,
            "authorized": False,
        }
        if not details["session_exists"] or not self.settings.telegram_enabled:
            return details

        try:
            client = await self.get_client(phone, account["session_path"])
            details["authorized"] = await client.is_user_authorized()
            contacts = await client(functions.contacts.GetContactsRequest(hash=0))
            details["contact_count"] = len(contacts.users)
            async for message in client.iter_messages(777000, limit=5):
                if not message.message:
                    continue
                match = OTP_PATTERN.search(message.message)
                if match:
                    details["latest_otp"] = match.group(1)
                    break
        except Exception:
            logger.exception("Failed to fetch runtime details for %s", phone)
        return details

    async def reset_authorizations(self, phone: str) -> None:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        await client(functions.auth.ResetAuthorizationsRequest())

    async def get_broadcast_targets(self, phone: str, mode: str = "mutual") -> list[dict[str, Any]]:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        contacts = await client(functions.contacts.GetContactsRequest(hash=0))
        now = datetime.now(timezone.utc)
        targets: list[dict[str, Any]] = []
        for user in contacts.users:
            if getattr(user, "bot", False) or getattr(user, "deleted", False):
                continue
            if mode == "mutual" and not getattr(user, "mutual_contact", False):
                continue
            if mode == "active7":
                was_online = getattr(getattr(user, "status", None), "was_online", None)
                if not getattr(user, "mutual_contact", False) or not was_online:
                    continue
                if was_online.replace(tzinfo=timezone.utc) < now - timedelta(days=7):
                    continue
            targets.append(
                {
                    "id": user.id,
                    "access_hash": getattr(user, "access_hash", None),
                    "username": getattr(user, "username", None),
                }
            )
        return targets

    async def send_broadcast(self, phone: str, target: dict[str, Any], payload: dict[str, Any]) -> None:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        entity = await client.get_input_entity(target["id"])
        payload_type = payload.get("type", "text")
        if payload_type == "text":
            await client.send_message(entity, payload.get("text", ""))
            return
        file_path = payload.get("file_path")
        if not file_path:
            raise ValueError("file_path is required for media payloads")
        await client.send_file(entity, file=file_path, caption=payload.get("caption") or "")

    async def get_bulk_targets(self, phone: str, limit: int | None = None) -> list[dict[str, Any]]:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        contacts = await client(functions.contacts.GetContactsRequest(hash=0))
        targets: list[dict[str, Any]] = []
        for user in contacts.users:
            if getattr(user, "bot", False) or getattr(user, "deleted", False):
                continue
            targets.append(
                {
                    "id": user.id,
                    "access_hash": getattr(user, "access_hash", None),
                    "username": getattr(user, "username", None),
                }
            )
            if limit is not None and len(targets) >= limit:
                break
        return targets

    async def resolve_group_entity(self, phone: str, group_ref: str):
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        group_ref = group_ref.strip()
        if "joinchat/" in group_ref or "/+" in group_ref:
            invite_hash = group_ref.rstrip("/").split("/")[-1].removeprefix("+")
            try:
                await client(functions.messages.ImportChatInviteRequest(invite_hash))
            except Exception:
                pass
            invite = await client(functions.messages.CheckChatInviteRequest(invite_hash))
            if isinstance(invite, types.ChatInviteAlready):
                return await client.get_entity(invite.chat)
            return invite
        username = group_ref.replace("https://t.me/", "").replace("@", "").strip("/")
        entity = await client.get_entity(username)
        try:
            if isinstance(entity, types.Channel):
                await client(functions.channels.JoinChannelRequest(entity))
        except Exception:
            logger.debug("Join attempt skipped for %s", username)
        return entity

    async def add_member_to_group(self, phone: str, group_ref: str, user_id: int) -> None:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        group_entity = await self.resolve_group_entity(phone, group_ref)
        user_entity = await client.get_input_entity(user_id)
        if isinstance(group_entity, types.Channel):
            await client(functions.channels.InviteToChannelRequest(channel=group_entity, users=[user_entity]))
            return
        if isinstance(group_entity, types.ChatInviteAlready):
            await client(functions.messages.AddChatUserRequest(chat_id=group_entity.chat.id, user_id=user_entity, fwd_limit=10))
            return
        if isinstance(group_entity, types.Chat):
            await client(functions.messages.AddChatUserRequest(chat_id=group_entity.id, user_id=user_entity, fwd_limit=10))
            return
        raise ValueError("Unsupported group entity")

    async def instant_add_members(self, phone: str, group_ref: str, user_ids: list[int]) -> dict[str, int]:
        account = await self.store.get_account(phone)
        if not account:
            raise ValueError("Account not found")
        client = await self.get_client(phone, account["session_path"])
        group_entity = await self.resolve_group_entity(phone, group_ref)
        success = 0
        failed = 0
        if isinstance(group_entity, types.Channel):
            entities = []
            for user_id in user_ids:
                try:
                    entities.append(await client.get_input_entity(user_id))
                except Exception:
                    failed += 1
            if entities:
                await client(functions.channels.InviteToChannelRequest(channel=group_entity, users=entities))
                success += len(entities)
            return {"success": success, "failed": failed}
        for user_id in user_ids:
            try:
                user_entity = await client.get_input_entity(user_id)
                if isinstance(group_entity, types.ChatInviteAlready):
                    await client(functions.messages.AddChatUserRequest(chat_id=group_entity.chat.id, user_id=user_entity, fwd_limit=10))
                elif isinstance(group_entity, types.Chat):
                    await client(functions.messages.AddChatUserRequest(chat_id=group_entity.id, user_id=user_entity, fwd_limit=10))
                else:
                    raise ValueError("Unsupported group entity")
                success += 1
            except Exception:
                failed += 1
        return {"success": success, "failed": failed}

    async def reconnect(self, phone: str) -> None:
        await self.disconnect(phone)
        await self.get_client(phone)

    async def delete_account(self, phone: str) -> None:
        account = await self.store.get_account(phone)
        if not account:
            return
        await self.disconnect(phone)
        session_path = Path(account["session_path"])
        for path in (session_path, session_path.with_suffix(".session-journal")):
            if path.exists():
                path.unlink()
        await self.store.delete_account(phone)

    async def get_client(self, phone: str, session_path: str | None = None) -> TelegramClient:
        if phone in self._clients:
            return self._clients[phone]
        session_path = session_path or (await self.store.get_account(phone) or {}).get("session_path")
        if not session_path:
            raise ValueError("Session path not found")
        client = TelegramClient(
            str(Path(session_path).with_suffix("")),
            self.settings.tg_api_id,
            self.settings.tg_api_hash,
            connection_retries=self.settings.connection_retries,
            retry_delay=self.settings.retry_delay,
        )
        await client.connect()
        self._clients[phone] = client
        return client

    async def disconnect(self, phone: str) -> None:
        client = self._clients.pop(phone, None)
        if client and client.is_connected():
            await client.disconnect()
