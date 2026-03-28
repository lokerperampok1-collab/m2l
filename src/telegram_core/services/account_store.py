import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite


@dataclass(slots=True)
class QueueJob:
    id: int
    job_type: str
    payload: dict[str, Any]
    attempts: int


class AccountStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path

    async def initialize(self, admin_ids: list[int]) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS accounts (
                    phone TEXT PRIMARY KEY,
                    session_path TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    last_login_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    has_2fa_password INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS account_meta (
                    phone TEXT PRIMARY KEY,
                    meta_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(phone) REFERENCES accounts(phone) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS broadcast_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    scheduled_at TEXT,
                    completed_at TEXT,
                    result_summary TEXT
                );
                CREATE TABLE IF NOT EXISTS queue_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    run_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    locked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS bulk_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    started_at TEXT,
                    completed_at TEXT,
                    result_summary TEXT
                );
                CREATE TABLE IF NOT EXISTS add_member_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    completed_at TEXT,
                    result_summary TEXT
                );
                CREATE TABLE IF NOT EXISTS uploads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    owner TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS admin_users (
                    admin_id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL DEFAULT 'admin'
                );
                CREATE TABLE IF NOT EXISTS app_settings (
                    setting_key TEXT PRIMARY KEY,
                    setting_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            await db.executemany(
                "INSERT OR IGNORE INTO admin_users (admin_id, role) VALUES (?, 'admin')",
                [(admin_id,) for admin_id in admin_ids],
            )
            await db.commit()

    async def upsert_account(self, phone: str, session_path: str, status: str, has_2fa_password: bool) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                """
                INSERT INTO accounts (phone, session_path, status, has_2fa_password)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(phone) DO UPDATE SET
                    session_path=excluded.session_path,
                    status=excluded.status,
                    has_2fa_password=excluded.has_2fa_password,
                    last_login_at=CURRENT_TIMESTAMP
                """,
                (phone, session_path, status, int(has_2fa_password)),
            )
            await db.commit()

    async def save_account_meta(self, phone: str, meta: dict[str, Any]) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                """
                INSERT INTO account_meta (phone, meta_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(phone) DO UPDATE SET
                    meta_json=excluded.meta_json,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (phone, json.dumps(meta)),
            )
            await db.commit()

    async def get_account_meta(self, phone: str) -> dict[str, Any]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT meta_json
                FROM account_meta
                WHERE phone=?
                """,
                (phone,),
            )
            row = await cursor.fetchone()
            if not row:
                return {}
            return json.loads(row["meta_json"])

    async def set_account_has_2fa_password(self, phone: str, has_2fa_password: bool) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                "UPDATE accounts SET has_2fa_password=? WHERE phone=?",
                (int(has_2fa_password), phone),
            )
            await db.commit()

    async def get_app_setting(self, setting_key: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT setting_json
                FROM app_settings
                WHERE setting_key=?
                """,
                (setting_key,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            return json.loads(row["setting_json"])

    async def save_app_setting(self, setting_key: str, value: dict[str, Any]) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                """
                INSERT INTO app_settings (setting_key, setting_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(setting_key) DO UPDATE SET
                    setting_json=excluded.setting_json,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (setting_key, json.dumps(value)),
            )
            await db.commit()

    async def delete_app_setting(self, setting_key: str) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute("DELETE FROM app_settings WHERE setting_key=?", (setting_key,))
            await db.commit()

    async def create_broadcast_job(
        self,
        payload: dict[str, Any],
        scheduled_at: str | None = None,
        *,
        enqueue: bool = True,
    ) -> int:
        async with aiosqlite.connect(self.database_path) as db:
            cursor = await db.execute(
                "INSERT INTO broadcast_jobs (payload, status, scheduled_at) VALUES (?, ?, ?)",
                (json.dumps(payload), "queued" if enqueue else "processing", scheduled_at),
            )
            if enqueue:
                await db.execute(
                    "INSERT INTO queue_jobs (job_type, payload, status) VALUES ('broadcast', ?, 'queued')",
                    (json.dumps({"broadcast_job_id": cursor.lastrowid}),),
                )
            await db.commit()
            return int(cursor.lastrowid)

    async def get_broadcast_job(self, broadcast_job_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, scheduled_at, completed_at, result_summary
                FROM broadcast_jobs
                WHERE id=?
                """,
                (broadcast_job_id,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def get_latest_broadcast_job(self, phone: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, scheduled_at, completed_at, result_summary
                FROM broadcast_jobs
                WHERE json_extract(payload, '$.phone') = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (phone,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def list_recent_broadcast_jobs(self, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, scheduled_at, completed_at, result_summary
                FROM broadcast_jobs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                item["result_summary"] = json.loads(item["result_summary"]) if item["result_summary"] else None
                result.append(item)
            return result

    async def list_recent_broadcast_jobs(self, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, scheduled_at, completed_at, result_summary
                FROM broadcast_jobs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                item["result_summary"] = json.loads(item["result_summary"]) if item["result_summary"] else None
                result.append(item)
            return result

    async def create_bulk_job(self, payload: dict[str, Any]) -> int:
        async with aiosqlite.connect(self.database_path) as db:
            cursor = await db.execute(
                "INSERT INTO bulk_jobs (payload, status) VALUES (?, 'queued')",
                (json.dumps(payload),),
            )
            await db.execute(
                "INSERT INTO queue_jobs (job_type, payload, status) VALUES ('bulk_broadcast', ?, 'queued')",
                (json.dumps({"bulk_job_id": cursor.lastrowid}),),
            )
            await db.commit()
            return int(cursor.lastrowid)

    async def get_bulk_job(self, bulk_job_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, started_at, completed_at, result_summary
                FROM bulk_jobs
                WHERE id=?
                """,
                (bulk_job_id,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def update_bulk_job(
        self,
        bulk_job_id: int,
        *,
        status: str | None = None,
        started: bool = False,
        completed: bool = False,
        result_summary: dict[str, Any] | None = None,
    ) -> None:
        sets: list[str] = []
        values: list[Any] = []
        if status is not None:
            sets.append("status=?")
            values.append(status)
        if started:
            sets.append("started_at=CURRENT_TIMESTAMP")
        if completed:
            sets.append("completed_at=CURRENT_TIMESTAMP")
        if result_summary is not None:
            sets.append("result_summary=?")
            values.append(json.dumps(result_summary))
        if not sets:
            return
        values.append(bulk_job_id)
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(f"UPDATE bulk_jobs SET {', '.join(sets)} WHERE id=?", tuple(values))
            await db.commit()

    async def has_active_bulk_job(self) -> bool:
        async with aiosqlite.connect(self.database_path) as db:
            cursor = await db.execute(
                "SELECT 1 FROM bulk_jobs WHERE status IN ('queued', 'running', 'paused') LIMIT 1"
            )
            row = await cursor.fetchone()
            return row is not None

    async def get_active_bulk_job(self) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, started_at, completed_at, result_summary
                FROM bulk_jobs
                WHERE status IN ('queued', 'running', 'paused')
                ORDER BY id DESC
                LIMIT 1
                """
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def create_add_member_job(self, payload: dict[str, Any]) -> int:
        async with aiosqlite.connect(self.database_path) as db:
            cursor = await db.execute(
                "INSERT INTO add_member_jobs (payload, status) VALUES (?, 'queued')",
                (json.dumps(payload),),
            )
            await db.execute(
                "INSERT INTO queue_jobs (job_type, payload, status) VALUES ('add_members', ?, 'queued')",
                (json.dumps({"add_member_job_id": cursor.lastrowid}),),
            )
            await db.commit()
            return int(cursor.lastrowid)

    async def get_add_member_job(self, job_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, completed_at, result_summary
                FROM add_member_jobs
                WHERE id=?
                """,
                (job_id,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def get_latest_add_member_job(self, phone: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, completed_at, result_summary
                FROM add_member_jobs
                WHERE json_extract(payload, '$.phone') = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (phone,),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["result_summary"] = json.loads(result["result_summary"]) if result["result_summary"] else None
            return result

    async def list_recent_bulk_jobs(self, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, started_at, completed_at, result_summary
                FROM bulk_jobs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                item["result_summary"] = json.loads(item["result_summary"]) if item["result_summary"] else None
                result.append(item)
            return result

    async def list_recent_add_member_jobs(self, limit: int = 5) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT id, payload, status, created_at, completed_at, result_summary
                FROM add_member_jobs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["payload"] = json.loads(item["payload"])
                item["result_summary"] = json.loads(item["result_summary"]) if item["result_summary"] else None
                result.append(item)
            return result

    async def update_add_member_job(
        self,
        job_id: int,
        *,
        status: str | None = None,
        completed: bool = False,
        result_summary: dict[str, Any] | None = None,
    ) -> None:
        sets: list[str] = []
        values: list[Any] = []
        if status is not None:
            sets.append("status=?")
            values.append(status)
        if completed:
            sets.append("completed_at=CURRENT_TIMESTAMP")
        if result_summary is not None:
            sets.append("result_summary=?")
            values.append(json.dumps(result_summary))
        if not sets:
            return
        values.append(job_id)
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(f"UPDATE add_member_jobs SET {', '.join(sets)} WHERE id=?", tuple(values))
            await db.commit()

    async def update_broadcast_job(
        self,
        broadcast_job_id: int,
        *,
        status: str | None = None,
        result_summary: dict[str, Any] | None = None,
        completed: bool = False,
    ) -> None:
        sets: list[str] = []
        values: list[Any] = []
        if status is not None:
            sets.append("status=?")
            values.append(status)
        if result_summary is not None:
            sets.append("result_summary=?")
            values.append(json.dumps(result_summary))
        if completed:
            sets.append("completed_at=CURRENT_TIMESTAMP")
        if not sets:
            return
        values.append(broadcast_job_id)
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                f"UPDATE broadcast_jobs SET {', '.join(sets)} WHERE id=?",
                tuple(values),
            )
            await db.commit()

    async def enqueue_job(self, job_type: str, payload: dict[str, Any]) -> int:
        async with aiosqlite.connect(self.database_path) as db:
            cursor = await db.execute(
                "INSERT INTO queue_jobs (job_type, payload, status) VALUES (?, ?, 'queued')",
                (job_type, json.dumps(payload)),
            )
            await db.commit()
            return int(cursor.lastrowid)

    async def claim_next_job(self) -> QueueJob | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT id, job_type, payload, attempts FROM queue_jobs WHERE status='queued' ORDER BY id ASC LIMIT 1"
            )
            row = await cursor.fetchone()
            if not row:
                return None
            await db.execute(
                "UPDATE queue_jobs SET status='processing', locked_at=CURRENT_TIMESTAMP WHERE id=?",
                (row["id"],),
            )
            await db.commit()
            return QueueJob(
                id=int(row["id"]),
                job_type=str(row["job_type"]),
                payload=json.loads(row["payload"]),
                attempts=int(row["attempts"]),
            )

    async def mark_job_done(self, job_id: int) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute("UPDATE queue_jobs SET status='done', locked_at=NULL WHERE id=?", (job_id,))
            await db.commit()

    async def mark_job_failed(self, job_id: int, retry: bool) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                "UPDATE queue_jobs SET status=?, attempts=attempts + 1, locked_at=NULL WHERE id=?",
                ("queued" if retry else "failed", job_id),
            )
            await db.commit()

    async def save_upload(self, file_path: str, file_type: str, file_size: int, owner: str | None) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute(
                "INSERT INTO uploads (file_path, file_type, file_size, owner) VALUES (?, ?, ?, ?)",
                (file_path, file_type, file_size, owner),
            )
            await db.commit()

    async def get_accounts(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT phone, session_path, created_at, last_login_at, has_2fa_password, status FROM accounts ORDER BY last_login_at DESC"
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_account(self, phone: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT phone, session_path, created_at, last_login_at, has_2fa_password, status
                FROM accounts
                WHERE phone=?
                """,
                (phone,),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def delete_account(self, phone: str) -> None:
        async with aiosqlite.connect(self.database_path) as db:
            await db.execute("DELETE FROM account_meta WHERE phone=?", (phone,))
            await db.execute("DELETE FROM accounts WHERE phone=?", (phone,))
            await db.commit()
