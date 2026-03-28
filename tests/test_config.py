import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from telegram_core.config import load_dotenv_file, parse_dotenv_line


def test_parse_dotenv_line_supports_quotes():
    assert parse_dotenv_line('BOT_TOKEN="abc:123"') == ("BOT_TOKEN", "abc:123")
    assert parse_dotenv_line("ADMIN_IDS=1,2,3") == ("ADMIN_IDS", "1,2,3")
    assert parse_dotenv_line("# comment") is None


def test_load_dotenv_file_does_not_override_existing_env(tmp_path: Path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text("BOT_TOKEN=from-file\nADMIN_IDS=1,2,3\n", encoding="utf-8")
    monkeypatch.setenv("BOT_TOKEN", "from-env")
    monkeypatch.delenv("ADMIN_IDS", raising=False)

    load_dotenv_file(dotenv)

    assert os.environ["BOT_TOKEN"] == "from-env"
    assert os.environ["ADMIN_IDS"] == "1,2,3"
