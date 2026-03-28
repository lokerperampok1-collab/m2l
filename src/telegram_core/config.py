import os
from dataclasses import dataclass, field
from pathlib import Path


def parse_dotenv_line(raw_line: str) -> tuple[str, str] | None:
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key:
        return None
    if value and value[0] == value[-1] and value[0] in {'"', "'"}:
        value = value[1:-1]
    return key, value


def load_dotenv_file(path: Path, *, override: bool = False) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        parsed = parse_dotenv_line(raw_line)
        if not parsed:
            continue
        key, value = parsed
        if not override and key in os.environ:
            continue
        os.environ[key] = value


@dataclass(slots=True)
class Settings:
    app_name: str = "Telegram Core"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    secret_key: str = "change-me"
    base_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parents[2])
    data_dir: Path = field(init=False)
    sessions_dir: Path = field(init=False)
    uploads_dir: Path = field(init=False)
    runtime_dir: Path = field(init=False)
    database_path: Path = field(init=False)
    tg_api_id: int | None = None
    tg_api_hash: str | None = None
    bot_token: str | None = None
    admin_ids: list[int] = field(default_factory=list)
    otp_timeout_seconds: int = 600
    connection_retries: int = 3
    retry_delay: int = 5
    queue_poll_seconds: int = 5

    def __post_init__(self) -> None:
        self.data_dir = self.base_dir / "data"
        self.sessions_dir = self.data_dir / "sessions"
        self.uploads_dir = self.data_dir / "uploads"
        self.runtime_dir = self.data_dir / "runtime"
        self.database_path = self.data_dir / "app.db"

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.tg_api_id and self.tg_api_hash)

    @property
    def bot_enabled(self) -> bool:
        return bool(self.bot_token)


def parse_admin_ids(raw_value: str | None) -> list[int]:
    if not raw_value:
        return []
    result: list[int] = []
    for chunk in raw_value.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            result.append(int(chunk))
        except ValueError:
            continue
    return result


def load_settings() -> Settings:
    base_dir = Path(__file__).resolve().parents[2]
    load_dotenv_file(base_dir / ".env")
    settings = Settings(
        debug=os.getenv("DEBUG", "false").lower() == "true",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        secret_key=os.getenv("SECRET_KEY", "change-me"),
        base_dir=base_dir,
        tg_api_id=int(os.getenv("TG_API_ID")) if os.getenv("TG_API_ID") else None,
        tg_api_hash=os.getenv("TG_API_HASH"),
        bot_token=os.getenv("BOT_TOKEN"),
        admin_ids=parse_admin_ids(os.getenv("ADMIN_IDS")),
        otp_timeout_seconds=int(os.getenv("OTP_TIMEOUT_SECONDS", "600")),
        connection_retries=int(os.getenv("TG_CONNECTION_RETRIES", "3")),
        retry_delay=int(os.getenv("TG_RETRY_DELAY", "5")),
        queue_poll_seconds=int(os.getenv("QUEUE_POLL_SECONDS", "5")),
    )
    for path in (settings.data_dir, settings.sessions_dir, settings.uploads_dir, settings.runtime_dir):
        path.mkdir(parents=True, exist_ok=True)
    return settings
