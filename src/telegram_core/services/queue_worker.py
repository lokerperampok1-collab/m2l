import asyncio
import logging

from telegram_core.services.add_members import AddMembersService
from telegram_core.services.account_store import AccountStore
from telegram_core.services.broadcasts import BroadcastService


logger = logging.getLogger(__name__)


class QueueWorker:
    def __init__(
        self,
        store: AccountStore,
        broadcasts: BroadcastService,
        add_members: AddMembersService,
        poll_seconds: int = 5,
    ) -> None:
        self.store = store
        self.broadcasts = broadcasts
        self.add_members = add_members
        self.poll_seconds = poll_seconds
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._run(), name="queue-worker")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        while not self._stop.is_set():
            job = await self.store.claim_next_job()
            if not job:
                await asyncio.sleep(self.poll_seconds)
                continue
            try:
                if job.job_type == "broadcast":
                    await self.broadcasts.process_job(job.payload)
                elif job.job_type == "bulk_broadcast":
                    await self.broadcasts.process_bulk_job(job.payload)
                elif job.job_type == "add_members":
                    await self.add_members.process_job(job.payload)
                await self.store.mark_job_done(job.id)
            except Exception:
                logger.exception("Queue job %s failed", job.id)
                await self.store.mark_job_failed(job.id, retry=job.attempts < 2)
