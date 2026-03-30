import asyncio
import logging
import re
from datetime import datetime, timezone
from typing import Any

from telethon.errors import FloodWaitError

from telegram_core.services.account_locks import AccountLockManager
from telegram_core.services.account_runtime import AccountRuntimeService
from telegram_core.services.account_store import AccountStore


logger = logging.getLogger(__name__)
FLOOD_WAIT_PATTERN = re.compile(r"wait of (\d+)", re.IGNORECASE)


class AddMembersService:
    AUTO_ADD_KEY = "auto_add_group"
    AUTO_BROADCAST_KEY = "auto_broadcast_payload"
    AUTO_ADD_MODES = {"mutual", "active7", "active30"}

    def __init__(self, store: AccountStore, runtime_service: AccountRuntimeService, locks: AccountLockManager) -> None:
        self.store = store
        self.runtime_service = runtime_service
        self.locks = locks

    async def create_job(self, payload: dict[str, Any]) -> int:
        return await self.store.create_add_member_job(payload)

    async def get_auto_add_config(self) -> dict[str, Any] | None:
        return await self.store.get_app_setting(self.AUTO_ADD_KEY)

    @classmethod
    def normalize_auto_add_mode(cls, mode: str | None) -> str:
        if mode in cls.AUTO_ADD_MODES:
            return str(mode)
        return "mutual"

    @classmethod
    def describe_auto_add_mode(cls, mode: str | None) -> str:
        labels = {
            "mutual": "semua mutual",
            "active7": "mutual 7hari",
            "active30": "mutual 30hari",
        }
        return labels[cls.normalize_auto_add_mode(mode)]

    async def set_auto_add_config(self, group_ref: str, updated_by: int, target_mode: str | None = None) -> dict[str, Any]:
        existing = await self.get_auto_add_config() or {}
        config = {
            "group_ref": group_ref,
            "updated_by": updated_by,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "enabled": bool(existing.get("enabled", False)),
            "target_mode": self.normalize_auto_add_mode(target_mode or existing.get("target_mode")),
        }
        await self.store.save_app_setting(self.AUTO_ADD_KEY, config)
        return config

    async def set_auto_add_target_mode(self, target_mode: str, updated_by: int) -> dict[str, Any] | None:
        config = await self.get_auto_add_config()
        if not config:
            return None
        config = dict(config)
        config["target_mode"] = self.normalize_auto_add_mode(target_mode)
        config["updated_by"] = updated_by
        config["updated_at"] = datetime.now(timezone.utc).isoformat()
        await self.store.save_app_setting(self.AUTO_ADD_KEY, config)
        return config

    async def clear_auto_add_config(self) -> None:
        await self.store.delete_app_setting(self.AUTO_ADD_KEY)

    async def is_auto_add_enabled(self) -> bool:
        config = await self.get_auto_add_config()
        if not config:
            return False
        if "enabled" in config:
            return bool(config["enabled"])
        other = await self.store.get_app_setting(self.AUTO_BROADCAST_KEY)
        if not other:
            return True
        if "enabled" in other:
            return not bool(other["enabled"])
        return False

    async def set_auto_add_enabled(self, enabled: bool) -> dict[str, Any] | None:
        config = await self.get_auto_add_config()
        if not config:
            return None
        config = dict(config)
        config["enabled"] = bool(enabled)
        await self.store.save_app_setting(self.AUTO_ADD_KEY, config)
        if enabled:
            other = await self.store.get_app_setting(self.AUTO_BROADCAST_KEY)
            if other:
                other = dict(other)
                other["enabled"] = False
                await self.store.save_app_setting(self.AUTO_BROADCAST_KEY, other)
        return config

    async def run_auto_add(self, phone: str) -> dict[str, Any]:
        config = await self.get_auto_add_config()
        if not config or not config.get("group_ref"):
            return {"status": "skipped", "reason": "config belum diatur"}
        if not await self.is_auto_add_enabled():
            return {"status": "skipped", "reason": "fitur nonaktif"}

        group_ref = str(config["group_ref"]).strip()
        target_mode = self.normalize_auto_add_mode(config.get("target_mode"))
        target_label = self.describe_auto_add_mode(target_mode)
        await self.runtime_service.resolve_group_entity(phone, group_ref)
        targets = await self.runtime_service.get_broadcast_targets(phone, target_mode)
        user_ids = [target["id"] for target in targets]
        total = len(user_ids)

        if total <= 100:
            result = await self.runtime_service.instant_add_members(phone, group_ref, user_ids)
            return {
                "status": "success",
                "mode": "instant",
                "group": group_ref,
                "target_mode": target_mode,
                "target_label": target_label,
                "summary": {
                    "total": total,
                    "success": result["success"],
                    "skipped": result["skipped"],
                    "failed": result["failed"],
                },
            }

        job_id = await self.create_job({"phone": phone, "group": group_ref, "users": user_ids})
        return {
            "status": "queued",
            "mode": "queue",
            "group": group_ref,
            "job_id": job_id,
            "total": total,
            "target_mode": target_mode,
            "target_label": target_label,
        }

    async def process_job(self, payload: dict[str, Any]) -> None:
        job_id = payload["add_member_job_id"]
        job = await self.store.get_add_member_job(job_id)
        if not job:
            raise ValueError("Add member job not found")

        add_payload = job["payload"]
        phone = add_payload["phone"]
        users = add_payload["users"]
        group = add_payload["group"]
        acquired = await self.locks.acquire(phone, {"type": "add", "group": group, "job_id": job_id})
        if not acquired:
            raise RuntimeError(f"Account {phone} is locked")

        success = 0
        skipped = 0
        failed = 0
        try:
            await self.store.update_add_member_job(
                job_id,
                status="processing",
                result_summary=self._build_summary(
                    phone,
                    group,
                    total=len(users),
                    current=0,
                    success=0,
                    skipped=0,
                    failed=0,
                    note="Menyiapkan...",
                ),
            )
            for index, user_id in enumerate(users, start=1):
                note = None
                try:
                    if index > 1 and index % 101 == 0:
                        note = "Cooldown checkpoint"
                        await self.store.update_add_member_job(
                            job_id,
                            result_summary=self._build_summary(
                                phone,
                                group,
                                total=len(users),
                                current=index,
                                success=success,
                                skipped=skipped,
                                failed=failed,
                                current_user=str(user_id),
                                note=note,
                            ),
                        )
                        await asyncio.sleep(60)
                        await self.runtime_service.reconnect(phone)
                    await self.runtime_service.add_member_to_group(phone, group, user_id)
                    success += 1
                except FloodWaitError as exc:
                    skipped += 1
                    note = f"Flood wait {exc.seconds}s"
                    await asyncio.sleep(exc.seconds + 5)
                    await self.runtime_service.reconnect(phone)
                except Exception as exc:
                    message = str(exc)
                    if "PEER_FLOOD" in message:
                        failed += 1
                        raise RuntimeError("PEER_FLOOD")
                    if self._is_skip_error(message):
                        skipped += 1
                    elif self._is_stop_error(message):
                        failed += 1
                        raise RuntimeError(message)
                    else:
                        failed += 1
                await self.store.update_add_member_job(
                    job_id,
                    result_summary=self._build_summary(
                        phone,
                        group,
                        total=len(users),
                        current=index,
                        success=success,
                        skipped=skipped,
                        failed=failed,
                        current_user=str(user_id),
                        note=note,
                    ),
                )
            await self.store.update_add_member_job(
                job_id,
                status="done",
                completed=True,
                result_summary=self._build_summary(
                    phone,
                    group,
                    total=len(users),
                    current=len(users),
                    success=success,
                    skipped=skipped,
                    failed=failed,
                    state="DONE",
                ),
            )
        except Exception as exc:
            logger.exception("Add member job %s failed", job_id)
            await self.store.update_add_member_job(
                job_id,
                status="failed",
                completed=True,
                result_summary=self._build_summary(
                    phone,
                    group,
                    total=len(users),
                    current=min(len(users), success + skipped + failed),
                    success=success,
                    skipped=skipped,
                    failed=failed,
                    state="FAILED",
                    note=str(exc),
                ),
            )
            raise
        finally:
            await self.locks.release(phone)

    def _is_skip_error(self, message: str) -> bool:
        markers = [
            "USER_PRIVACY_RESTRICTED",
            "USER_ALREADY_PARTICIPANT",
            "USER_NOT_MUTUAL_CONTACT",
            "USER_IS_BLOCKED",
        ]
        return any(marker in message for marker in markers)

    def _is_stop_error(self, message: str) -> bool:
        markers = ["CHAT_ADMIN_REQUIRED", "CHAT_WRITE_FORBIDDEN"]
        return any(marker in message for marker in markers)

    def _build_summary(
        self,
        phone: str,
        group: str,
        *,
        total: int,
        current: int,
        success: int,
        skipped: int,
        failed: int,
        state: str = "RUNNING",
        current_user: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        summary = {
            "state": state,
            "phone": phone,
            "group": group,
            "total": total,
            "current": current,
            "success": success,
            "skipped": skipped,
            "failed": failed,
        }
        if current_user:
            summary["current_user"] = current_user
        if note:
            summary["note"] = note
        return summary
