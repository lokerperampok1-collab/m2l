import asyncio
import time


class AccountLockManager:
    def __init__(self, stale_seconds: int = 24 * 60 * 60) -> None:
        self.stale_seconds = stale_seconds
        self._locks: dict[str, dict[str, object]] = {}
        self._guard = asyncio.Lock()

    async def acquire(self, phone: str, meta: dict[str, object] | None = None) -> bool:
        async with self._guard:
            self.cleanup_stale()
            if phone in self._locks:
                return False
            self._locks[phone] = {
                "started_at": time.time(),
                "meta": meta or {},
            }
            return True

    async def release(self, phone: str) -> None:
        async with self._guard:
            self._locks.pop(phone, None)

    async def is_locked(self, phone: str) -> bool:
        async with self._guard:
            self.cleanup_stale()
            return phone in self._locks

    def cleanup_stale(self) -> None:
        now = time.time()
        stale = [
            phone for phone, value in self._locks.items()
            if now - float(value["started_at"]) > self.stale_seconds
        ]
        for phone in stale:
            self._locks.pop(phone, None)
