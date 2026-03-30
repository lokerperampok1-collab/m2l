import asyncio
import logging
from pathlib import Path
from typing import Any

import httpx
from telethon.errors import FloodWaitError

from telegram_core.config import Settings
from telegram_core.services.account_locks import AccountLockManager
from telegram_core.services.account_runtime import AccountRuntimeService
from telegram_core.services.account_store import AccountStore


logger = logging.getLogger(__name__)


class BroadcastService:
    AUTO_BROADCAST_KEY = "auto_broadcast_payload"
    AUTO_ADD_KEY = "auto_add_group"

    def __init__(
        self,
        store: AccountStore,
        runtime_service: AccountRuntimeService,
        locks: AccountLockManager,
        settings: Settings,
    ) -> None:
        self.store = store
        self.runtime_service = runtime_service
        self.locks = locks
        self.settings = settings
        self._bulk_controls: dict[int, dict[str, bool]] = {}

    async def create_job(self, payload: dict[str, Any], scheduled_at: str | None = None) -> int:
        payload.setdefault("target_mode", "mutual")
        return await self.store.create_broadcast_job(payload, scheduled_at=scheduled_at)

    async def get_auto_broadcast_payload(self) -> dict[str, Any] | None:
        return await self.store.get_app_setting(self.AUTO_BROADCAST_KEY)

    async def set_auto_broadcast_payload(self, payload: dict[str, Any]) -> None:
        existing = await self.get_auto_broadcast_payload() or {}
        merged = dict(payload)
        merged["enabled"] = bool(existing.get("enabled", False))
        await self.store.save_app_setting(self.AUTO_BROADCAST_KEY, merged)

    async def clear_auto_broadcast_payload(self) -> None:
        await self.store.delete_app_setting(self.AUTO_BROADCAST_KEY)

    async def is_auto_broadcast_enabled(self) -> bool:
        payload = await self.get_auto_broadcast_payload()
        if not payload:
            return False
        if "enabled" in payload:
            return bool(payload["enabled"])
        other = await self.store.get_app_setting(self.AUTO_ADD_KEY)
        if not other:
            return True
        if "enabled" in other:
            return not bool(other["enabled"])
        return False

    async def set_auto_broadcast_enabled(self, enabled: bool) -> dict[str, Any] | None:
        payload = await self.get_auto_broadcast_payload()
        if not payload:
            return None
        payload = dict(payload)
        payload["enabled"] = bool(enabled)
        await self.store.save_app_setting(self.AUTO_BROADCAST_KEY, payload)
        if enabled:
            other = await self.store.get_app_setting(self.AUTO_ADD_KEY)
            if other:
                other = dict(other)
                other["enabled"] = False
                await self.store.save_app_setting(self.AUTO_ADD_KEY, other)
        return payload

    async def run_auto_broadcast(self, phone: str) -> dict[str, Any]:
        payload = await self.get_auto_broadcast_payload()
        if not payload:
            return {"status": "skipped", "reason": "payload_not_configured"}
        if not await self.is_auto_broadcast_enabled():
            return {"status": "skipped", "reason": "fitur nonaktif"}
        job_id = await self.store.create_broadcast_job(
            {"phone": phone, **payload, "target_mode": "mutual"},
            enqueue=False,
        )
        try:
            await self.process_job({"broadcast_job_id": job_id})
        except Exception as exc:
            job = await self.store.get_broadcast_job(job_id)
            return {"status": "failed", "job_id": job_id, "error": str(exc), "summary": (job or {}).get("result_summary")}
        job = await self.store.get_broadcast_job(job_id)
        return {"status": "success", "job_id": job_id, "summary": (job or {}).get("result_summary")}

    async def process_job(self, payload: dict[str, Any]) -> None:
        broadcast_job_id = payload["broadcast_job_id"]
        job = await self.store.get_broadcast_job(broadcast_job_id)
        if not job:
            raise ValueError("Broadcast job not found")

        broadcast_payload = job["payload"]
        phone = broadcast_payload["phone"]
        acquired = await self.locks.acquire(phone, {"broadcast_job_id": broadcast_job_id})
        if not acquired:
            raise RuntimeError(f"Account {phone} is locked")

        await self.store.update_broadcast_job(
            broadcast_job_id,
            status="processing",
            result_summary=self._build_single_summary(
                broadcast_payload,
                state="RUNNING",
                total=0,
                current=0,
                sent=0,
                failed=0,
                skipped=0,
            ),
        )
        sent = 0
        failed = 0
        skipped = 0
        try:
            prepared_payload = await self._prepare_payload(broadcast_payload)
            targets = await self.runtime_service.get_broadcast_targets(phone, broadcast_payload.get("target_mode", "mutual"))
            total = len(targets)
            await self.store.update_broadcast_job(
                broadcast_job_id,
                result_summary=self._build_single_summary(
                    broadcast_payload,
                    state="RUNNING",
                    total=total,
                    current=0,
                    sent=0,
                    failed=0,
                    skipped=0,
                ),
            )
            for index, target in enumerate(targets, start=1):
                while True:
                    try:
                        await self.runtime_service.send_broadcast(phone, target, prepared_payload)
                        sent += 1
                        break
                    except FloodWaitError as exc:
                        await self.store.update_broadcast_job(
                            broadcast_job_id,
                            result_summary=self._build_single_summary(
                                broadcast_payload,
                                state="WAITING_FLOOD",
                                total=total,
                                current=index,
                                sent=sent,
                                failed=failed,
                                skipped=skipped,
                                current_target=self._target_label(target),
                                wait_seconds=exc.seconds,
                            ),
                        )
                        await asyncio.sleep(exc.seconds + 3)
                    except Exception as exc:
                        message = str(exc)
                        if "PEER_FLOOD" in message:
                            raise RuntimeError("PEER_FLOOD")
                        if self._should_skip_target(message):
                            skipped += 1
                            break
                        failed += 1
                        break
                await self.store.update_broadcast_job(
                    broadcast_job_id,
                    result_summary=self._build_single_summary(
                        broadcast_payload,
                        state="RUNNING",
                        total=total,
                        current=index,
                        sent=sent,
                        failed=failed,
                        skipped=skipped,
                        current_target=self._target_label(target),
                    ),
                )
                await asyncio.sleep(1)
            await self.store.update_broadcast_job(
                broadcast_job_id,
                status="done",
                result_summary=self._build_single_summary(
                    broadcast_payload,
                    state="DONE",
                    total=total,
                    current=total,
                    sent=sent,
                    failed=failed,
                    skipped=skipped,
                ),
                completed=True,
            )
        except Exception as exc:
            logger.exception("Broadcast job %s failed", broadcast_job_id)
            await self.store.update_broadcast_job(
                broadcast_job_id,
                status="failed",
                result_summary=self._build_single_summary(
                    broadcast_payload,
                    state="FAILED",
                    total=locals().get("total", 0),
                    current=locals().get("index", 0),
                    sent=sent,
                    failed=failed,
                    skipped=skipped,
                    error=str(exc),
                ),
                completed=True,
            )
            raise
        finally:
            await self.locks.release(phone)

    async def create_bulk_job(self, payload: dict[str, Any]) -> int:
        if await self.store.has_active_bulk_job():
            raise RuntimeError("Bulk broadcast already running")
        if not payload.get("phones"):
            raise RuntimeError("No accounts selected")
        payload.setdefault("limit_per_account", "all")
        payload.setdefault("delay_ms", 1000)
        payload["target_mode"] = "mutual"
        return await self.store.create_bulk_job(payload)

    async def process_bulk_job(self, payload: dict[str, Any]) -> None:
        bulk_job_id = payload["bulk_job_id"]
        job = await self.store.get_bulk_job(bulk_job_id)
        if not job:
            raise ValueError("Bulk job not found")
        config = job["payload"]
        phones = config["phones"]
        delay_ms = int(config.get("delay_ms", 1000))
        limit_per_account = config.get("limit_per_account", "all")
        limit_value = None if limit_per_account == "all" else int(limit_per_account)
        controls = self._bulk_controls.setdefault(bulk_job_id, {"paused": False, "stopped": False})
        sent = 0
        failed = 0
        current_index = 0
        await self.store.update_bulk_job(
            bulk_job_id,
            status="running",
            started=True,
            result_summary={"state": "RUNNING", "total_accounts": len(phones), "current_account_index": 0, "sent": 0, "failed": 0},
        )
        try:
            for index, phone in enumerate(phones, start=1):
                current_index = index
                if controls["stopped"]:
                    break
                while controls["paused"] and not controls["stopped"]:
                    await asyncio.sleep(1)
                if controls["stopped"]:
                    break
                try:
                    targets = await self.runtime_service.get_bulk_targets(phone, limit=limit_value)
                    account_payload = dict(config["payload"])
                    account_payload["phone"] = phone
                    account_payload["targets_override"] = targets
                    result = await self._run_single_account(phone, account_payload, delay_ms)
                    sent += result["sent"]
                    failed += result["failed"]
                except Exception:
                    logger.exception("Bulk account %s failed", phone)
                    failed += 1
                finally:
                    await self.runtime_service.disconnect(phone)
                await self.store.update_bulk_job(
                    bulk_job_id,
                    result_summary={
                        "state": "PAUSED" if controls["paused"] else "RUNNING",
                        "total_accounts": len(phones),
                        "current_account_index": index,
                        "sent": sent,
                        "failed": failed,
                    },
                )
            final_state = "STOPPED" if controls["stopped"] else "DONE"
            await self.store.update_bulk_job(
                bulk_job_id,
                status=final_state.lower(),
                completed=True,
                result_summary={
                    "state": final_state,
                    "total_accounts": len(phones),
                    "current_account_index": len(phones) if not controls["stopped"] else min(len(phones), current_index),
                    "sent": sent,
                    "failed": failed,
                },
            )
        finally:
            self._bulk_controls.pop(bulk_job_id, None)

    async def pause_bulk_job(self, bulk_job_id: int) -> None:
        controls = self._bulk_controls.setdefault(bulk_job_id, {"paused": False, "stopped": False})
        controls["paused"] = True
        job = await self.store.get_bulk_job(bulk_job_id)
        if job:
            summary = job["result_summary"] or {}
            summary["state"] = "PAUSED"
            await self.store.update_bulk_job(bulk_job_id, status="paused", result_summary=summary)

    async def resume_bulk_job(self, bulk_job_id: int) -> None:
        controls = self._bulk_controls.setdefault(bulk_job_id, {"paused": False, "stopped": False})
        controls["paused"] = False
        job = await self.store.get_bulk_job(bulk_job_id)
        if job:
            summary = job["result_summary"] or {}
            summary["state"] = "RUNNING"
            await self.store.update_bulk_job(bulk_job_id, status="running", result_summary=summary)

    async def stop_bulk_job(self, bulk_job_id: int) -> None:
        controls = self._bulk_controls.setdefault(bulk_job_id, {"paused": False, "stopped": False})
        controls["stopped"] = True
        controls["paused"] = False

    async def _run_single_account(self, phone: str, payload: dict[str, Any], delay_ms: int) -> dict[str, int]:
        acquired = await self.locks.acquire(phone, {"type": "bulk-broadcast"})
        if not acquired:
            raise RuntimeError(f"Account {phone} is locked")
        sent = 0
        failed = 0
        skipped = 0
        try:
            prepared_payload = await self._prepare_payload(payload)
            targets = payload.get("targets_override") or await self.runtime_service.get_broadcast_targets(phone, payload.get("target_mode", "mutual"))
            for target in targets:
                while True:
                    try:
                        await self.runtime_service.send_broadcast(phone, target, prepared_payload)
                        sent += 1
                        break
                    except FloodWaitError as exc:
                        await asyncio.sleep(exc.seconds + 3)
                    except Exception as exc:
                        message = str(exc)
                        if "PEER_FLOOD" in message:
                            raise RuntimeError("PEER_FLOOD")
                        if self._should_skip_target(message):
                            skipped += 1
                            break
                        failed += 1
                        break
                await asyncio.sleep(delay_ms / 1000)
            return {"sent": sent, "failed": failed}
        finally:
            await self.locks.release(phone)

    async def _prepare_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        prepared = dict(payload)
        if prepared.get("type") in {"photo", "document"} and prepared.get("file_url") and not prepared.get("file_path"):
            target = self.settings.runtime_dir / Path(prepared["file_url"]).name
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.get(prepared["file_url"])
                response.raise_for_status()
            target.write_bytes(response.content)
            prepared["file_path"] = str(target)
        return prepared

    def _should_skip_target(self, message: str) -> bool:
        skip_markers = [
            "Could not find the input entity",
            "USER_NOT_MUTUAL_CONTACT",
            "USER_IS_BLOCKED",
            "INPUT_USER_DEACTIVATED",
            "USER_PRIVACY_RESTRICTED",
            "CHAT_WRITE_FORBIDDEN",
        ]
        return any(marker in message for marker in skip_markers)

    def _build_single_summary(
        self,
        payload: dict[str, Any],
        *,
        state: str,
        total: int,
        current: int,
        sent: int,
        failed: int,
        skipped: int,
        current_target: str | None = None,
        wait_seconds: int | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        summary = {
            "state": state,
            "phone": payload["phone"],
            "target_mode": payload.get("target_mode", "mutual"),
            "total": total,
            "current": current,
            "sent": sent,
            "failed": failed,
            "skipped": skipped,
        }
        if current_target:
            summary["current_target"] = current_target
        if wait_seconds is not None:
            summary["wait_seconds"] = wait_seconds
        if error:
            summary["error"] = error
        return summary

    def _target_label(self, target: dict[str, Any]) -> str:
        return str(target.get("username") or target.get("id") or "-")
