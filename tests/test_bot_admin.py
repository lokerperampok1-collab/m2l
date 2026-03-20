import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from telegram_core.bot.handlers.start import (
    build_account_actions,
    build_accounts_keyboard,
    parse_account_range,
    render_add_members_progress,
    render_bulk_progress,
    render_jobs_summary,
)


def build_accounts(count: int) -> list[dict]:
    return [{"phone": f"+100{index}"} for index in range(1, count + 1)]


def test_parse_account_range_all():
    accounts = build_accounts(5)
    assert parse_account_range("all", accounts) == [account["phone"] for account in accounts]


def test_parse_account_range_slice():
    accounts = build_accounts(5)
    assert parse_account_range("2-4", accounts) == ["+1002", "+1003", "+1004"]


def test_parse_account_range_invalid():
    accounts = build_accounts(3)
    with pytest.raises(ValueError):
        parse_account_range("4-5", accounts)


def test_render_jobs_summary_includes_sections():
    text = render_jobs_summary(
        [{"id": 1, "status": "running", "payload": {"phone": "+1001"}, "result_summary": {"target_mode": "mutual", "sent": 5, "failed": 1, "skipped": 0}}],
        [{"id": 2, "status": "running", "result_summary": {"sent": 4, "failed": 1}}],
        [{"id": 3, "status": "done", "payload": {"phone": "+1001"}, "result_summary": {"success": 3, "failed": 1, "skipped": 0}}],
    )
    assert "Broadcast Jobs:" in text
    assert "Bulk Jobs:" in text
    assert "Add Member Jobs:" in text
    assert "#1 running" in text
    assert "#2 running" in text
    assert "#3 done" in text


def test_render_bulk_progress_matches_expected_shape():
    text = render_bulk_progress({"status": "running", "result_summary": {"state": "RUNNING", "current_account_index": 2, "total_accounts": 5, "sent": 10, "failed": 1}})
    assert "Bulk Broadcast status" in text
    assert "Current account: <code>2/5</code>" in text


def test_render_add_members_progress_matches_expected_shape():
    text = render_add_members_progress(
        {
            "status": "processing",
            "payload": {"phone": "+1001", "group": "@group"},
            "result_summary": {
                "state": "RUNNING",
                "phone": "+1001",
                "group": "@group",
                "total": 10,
                "current": 3,
                "success": 2,
                "skipped": 1,
                "failed": 0,
                "current_user": "12345",
                "note": "Preparing",
            },
        }
    )
    assert "Add Mutual Progress" in text
    assert "Total: <code>3/10</code>" in text
    assert "Current: <code>12345</code>" in text


def test_build_account_actions_keeps_navigation_on_top_row():
    keyboard = build_account_actions("+1001")
    first_row = keyboard.inline_keyboard[0]
    assert [button.text for button in first_row] == ["Refresh", "Bulk Broadcast", "List Accounts"]


def test_build_accounts_keyboard_always_shows_refresh():
    keyboard = build_accounts_keyboard([{"phone": "+1001"}], 0)
    first_action_row = keyboard.inline_keyboard[1]
    assert [button.text for button in first_action_row] == ["Refresh", "Filter Expired", "Bulk Broadcast"]


def test_build_accounts_keyboard_shows_show_all_in_expired_mode():
    keyboard = build_accounts_keyboard([{"phone": "+1001"}], 0, "expired")
    first_action_row = keyboard.inline_keyboard[1]
    assert [button.text for button in first_action_row] == ["Refresh", "Show All", "Bulk Broadcast"]
