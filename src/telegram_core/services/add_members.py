import asyncio
import logging
import re
from typing import Any

from telethon.errors import FloodWaitError

from telegram_core.services.account_locks import AccountLockManager
from telegram_core.services.account_runtime import AccountRuntimeService
from telegram_core.services.account_store import AccountStore


logger = logging.getLogger(__name__)
FLOOD_WAIT_PATTERN = re.compile(r"wait of (\d+)", re.IGNORECASE)


class AddMembersService:
    def __init__(self, store: AccountStore, runtime_service: AccountRuntimeService, locks: AccountLockManager) -> None:
        self.store = store
        self.runtime_service = runtime_service
        self.locks = locks

    async def create_job(self, payload: dict[str, Any]) -> int:
        return await self.store.create_add_member_job(payload)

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
