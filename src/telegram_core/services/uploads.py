from pathlib import Path

from fastapi import UploadFile

from telegram_core.services.account_store import AccountStore


class UploadService:
    def __init__(self, uploads_dir: Path, store: AccountStore) -> None:
        self.uploads_dir = uploads_dir
        self.store = store
        self.uploads_dir.mkdir(parents=True, exist_ok=True)

    async def save_upload(self, file: UploadFile, owner: str | None = None) -> Path:
        target = self.uploads_dir / file.filename
        content = await file.read()
        target.write_bytes(content)
        await self.store.save_upload(
            file_path=str(target),
            file_type=file.content_type or "application/octet-stream",
            file_size=len(content),
            owner=owner,
        )
        return target
