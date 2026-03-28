import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from telegram_core.bot.handlers.start import (
    auto_add_keyboard,
    auto_broadcast_keyboard,
    add_choice_keyboard,
    build_account_actions,
    build_accounts_keyboard,
    handle_auto_add_menu,
    handle_accounts,
    handle_start,
    parse_account_range,
    render_auto_add_config,
    render_auto_broadcast_payload,
    render_account_detail,
    render_add_members_progress,
    render_bulk_progress,
    render_jobs_summary,
)


def build_accounts(count: int) -> list[dict]:
    return [{"phone": f"+100{index}"} for index in range(1, count + 1)]


class DummyRuntime:
    def __init__(self, accounts: list[dict]):
        self._accounts = accounts

    async def list_accounts(self) -> list[dict]:
        return self._accounts

    async def list_valid_accounts(self) -> list[dict]:
        return self._accounts


class DummyAdminState:
    def __init__(self):
        self.calls: list[tuple[int, object, dict]] = []

    def set_step(self, user_id: int, step, **kwargs):
        self.calls.append((user_id, step, kwargs))


class DummyMessage:
    def __init__(self, user_id: int = 1):
        self.from_user = type("User", (), {"id": user_id})()
        self.answers: list[tuple[str, object]] = []

    async def answer(self, text: str, reply_markup=None):
        self.answers.append((text, reply_markup))


class DummyAddMembers:
    def __init__(self, config=None):
        self._config = config

    async def get_auto_add_config(self):
        return self._config

    async def is_auto_add_enabled(self):
        return bool((self._config or {}).get("enabled", False))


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


def test_build_account_actions_matches_ref_menu():
    keyboard = build_account_actions("+1001")
    assert [button.text for button in keyboard.inline_keyboard[0]] == ["📣 Broadcast"]
    assert [button.text for button in keyboard.inline_keyboard[1]] == ["👥 Sedot Kontak"]
    assert [button.text for button in keyboard.inline_keyboard[2]] == ["🗑 Hapus Sesi Lain"]
    assert [button.text for button in keyboard.inline_keyboard[3]] == ["🔐 Set 2FA (0707)"]
    assert [button.text for button in keyboard.inline_keyboard[4]] == ["⬅️ Kembali"]


def test_build_accounts_keyboard_always_shows_refresh():
    keyboard = build_accounts_keyboard([{"phone": "+1001"}], 0)
    first_action_row = keyboard.inline_keyboard[1]
    assert [button.text for button in first_action_row] == ["Refresh", "Filter Expired", "Bulk Broadcast"]


def test_build_account_actions_callbacks_keep_phone_context():
    keyboard = build_account_actions("+1001")
    assert keyboard.inline_keyboard[0][0].callback_data == "menu_broadcast:+1001"
    assert keyboard.inline_keyboard[1][0].callback_data == "menu_add_group:+1001"
    assert keyboard.inline_keyboard[2][0].callback_data == "menu_logout_others:+1001"
    assert keyboard.inline_keyboard[3][0].callback_data == "menu_set2fa:+1001"
    assert keyboard.inline_keyboard[4][0].callback_data == "menu_back:+1001"


def test_build_accounts_keyboard_shows_show_all_in_filtered_mode():
    keyboard = build_accounts_keyboard([{"phone": "+1001"}], 0, "filtered")
    first_action_row = keyboard.inline_keyboard[1]
    assert [button.text for button in first_action_row] == ["Refresh", "Show All", "Bulk Broadcast"]


def test_add_choice_keyboard_includes_new_instant_modes():
    keyboard = add_choice_keyboard()
    rows = [[button.text for button in row] for row in keyboard.inline_keyboard]
    assert rows == [
        ["Queue All Mutual"],
        ["Queue Active7"],
        ["Instant All Mutual"],
        ["Instant Active30"],
        ["Instant Active7"],
        ["Cancel"],
    ]


def test_auto_broadcast_keyboard_and_rendering():
    keyboard = auto_broadcast_keyboard(True, False)
    rows = [[button.text for button in row] for row in keyboard.inline_keyboard]
    assert rows == [["Set Teks"], ["Set Foto + Caption"], ["Preview"], ["Enable"], ["Clear"], ["Back"]]

    text_summary = render_auto_broadcast_payload({"type": "text", "text": "hello", "updated_by": 1, "enabled": True})
    assert "Status: enabled" in text_summary
    assert "Type: text" in text_summary
    assert "Text: hello" in text_summary

    empty_summary = render_auto_broadcast_payload(None)
    assert "belum diatur" in empty_summary


def test_auto_add_keyboard_and_rendering():
    keyboard = auto_add_keyboard(True, False)
    rows = [[button.text for button in row] for row in keyboard.inline_keyboard]
    assert rows == [["Set Group"], ["Preview"], ["Enable"], ["Clear"], ["Back"]]

    summary = render_auto_add_config({"group_ref": "@group", "updated_by": 1, "updated_at": "2026-03-28T12:00:00+00:00", "enabled": True})
    assert "Auto Add To Group" in summary
    assert "Status: enabled" in summary
    assert "Group: @group" in summary

    empty_summary = render_auto_add_config(None)
    assert "belum diatur" in empty_summary


def test_render_account_detail_matches_operator_style():
    text = render_account_detail(
        {
            "phone": "+1001",
            "contact_count": 100,
            "mutual_count": 40,
            "non_mutual_count": 60,
            "latest_otp": "12345",
        }
    )
    assert "Akun aktif" in text
    assert "Nomor: <code>+1001</code>" in text
    assert "Jumlah Kontak: <code>100</code>" in text
    assert "Mutual: <code>40</code>" in text
    assert "Non-Mutual: <code>60</code>" in text
    assert "Kode Verifikasi: <code>12345</code>" in text
    assert "Pilih menu:" in text
    assert "Created:" not in text
    assert "Authorized:" not in text


@pytest.mark.asyncio
async def test_handle_start_shows_account_list_for_admin():
    message = DummyMessage()
    runtime = DummyRuntime([{"phone": "+1001"}])
    admin_state = DummyAdminState()

    await handle_start(message, {1}, runtime, admin_state)

    assert len(message.answers) == 1
    assert message.answers[0][0] == "Accounts: 1 total, page 1/1"
    assert admin_state.calls == [(1, None, {"accounts_page": 0, "accounts_view": "all"})]


@pytest.mark.asyncio
async def test_handle_accounts_matches_start_alias():
    message = DummyMessage()
    runtime = DummyRuntime([{"phone": "+1001"}])
    admin_state = DummyAdminState()

    await handle_accounts(message, {1}, runtime, admin_state)

    assert len(message.answers) == 1
    assert message.answers[0][0] == "Accounts: 1 total, page 1/1"
    assert admin_state.calls == [(1, None, {"accounts_page": 0, "accounts_view": "all"})]


@pytest.mark.asyncio
async def test_handle_auto_add_menu_renders_current_config():
    message = DummyMessage()
    add_members = DummyAddMembers({"group_ref": "@group", "updated_by": 1, "updated_at": "2026-03-28T12:00:00+00:00", "enabled": True})
    admin_state = DummyAdminState()

    await handle_auto_add_menu(message, {1}, add_members, admin_state)

    assert len(message.answers) == 1
    assert "Auto Add To Group" in message.answers[0][0]
    assert "Group: @group" in message.answers[0][0]
    assert admin_state.calls == [(1, None, {})]
