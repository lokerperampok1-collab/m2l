from math import ceil
import re

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from telegram_core.services.add_members import AddMembersService
from telegram_core.services.admin_state import AdminStateStore
from telegram_core.services.account_runtime import AccountRuntimeService, ExpiredAccountError
from telegram_core.services.account_store import AccountStore
from telegram_core.services.broadcasts import BroadcastService


router = Router()
PAGE_SIZE = 10
RANGE_RE = re.compile(r"^\s*(\d+)\s*[-:]\s*(\d+)\s*$")


def is_admin(user_id: int, admin_ids: set[int]) -> bool:
    return user_id in admin_ids


async def safe_edit_text(message: Message, text: str, **kwargs) -> None:
    try:
        await message.edit_text(text, **kwargs)
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc):
            return
        raise


def build_accounts_keyboard(accounts: list[dict], page: int) -> InlineKeyboardMarkup:
    start = page * PAGE_SIZE
    end = start + PAGE_SIZE
    page_accounts = accounts[start:end]
    rows = [
        [InlineKeyboardButton(text=account["phone"], callback_data=f"acct:{account['phone']}")]
        for account in page_accounts
    ]
    rows.append([InlineKeyboardButton(text="📢 Bulk Broadcast", callback_data=f"menu_bulk_broadcast:{page}")])
    navigation: list[InlineKeyboardButton] = []
    if page > 0:
        navigation.append(InlineKeyboardButton(text="Prev", callback_data=f"accounts:{page-1}"))
    navigation.append(InlineKeyboardButton(text="Refresh", callback_data=f"accounts:{page}"))
    if end < len(accounts):
        navigation.append(InlineKeyboardButton(text="Next", callback_data=f"accounts:{page+1}"))
    rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_accounts_keyboard(accounts: list[dict], page: int, view: str = "all") -> InlineKeyboardMarkup:
    start = page * PAGE_SIZE
    end = start + PAGE_SIZE
    page_accounts = accounts[start:end]
    rows = [
        [InlineKeyboardButton(text=account["phone"], callback_data=f"acct:{account['phone']}")]
        for account in page_accounts
    ]
    rows.append(
        [
            InlineKeyboardButton(text="Refresh", callback_data=f"accounts:{page}:{view}"),
            InlineKeyboardButton(text="Filter Expired", callback_data=f"accounts_filter:{page}"),
            InlineKeyboardButton(text="Bulk Broadcast", callback_data=f"menu_bulk_broadcast:{page}"),
        ]
    )
    navigation: list[InlineKeyboardButton] = []
    if page > 0:
        navigation.append(InlineKeyboardButton(text="Prev", callback_data=f"accounts:{page-1}:{view}"))
    if end < len(accounts):
        navigation.append(InlineKeyboardButton(text="Next", callback_data=f"accounts:{page+1}:{view}"))
    if navigation:
        rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def load_accounts_for_view(runtime_service: AccountRuntimeService, view: str) -> list[dict]:
    if view == "expired":
        view = "filtered"
    if view == "filtered":
        return await runtime_service.list_valid_accounts()
    return await runtime_service.list_accounts()


def render_accounts_title(accounts: list[dict], page: int, view: str) -> str:
    total_pages = max(1, ceil(len(accounts) / PAGE_SIZE))
    label = "Filtered Accounts" if view == "filtered" else "Accounts"
    return f"{label}: {len(accounts)} total, page {page + 1}/{total_pages}"


def build_account_actions(phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📣 Broadcast", callback_data=f"menu_broadcast:{phone}")],
            [InlineKeyboardButton(text="👥 Sedot Kontak", callback_data=f"menu_add_group:{phone}")],
            [InlineKeyboardButton(text="🗑 Hapus Sesi Lain", callback_data=f"menu_logout_others:{phone}")],
            [InlineKeyboardButton(text="🧹 Hapus Chat", callback_data=f"menu_delete_chats:{phone}")],
            [InlineKeyboardButton(text="🔐 Set 2FA (0707)", callback_data=f"menu_set2fa:{phone}")],
            [InlineKeyboardButton(text="⬅️ Kembali", callback_data=f"menu_back:{phone}")],
        ]
    )


def bulk_delay_keyboard() -> InlineKeyboardMarkup:
    values = [1, 2, 3, 5, 10]
    rows = [[InlineKeyboardButton(text=f"{value}s", callback_data=f"bulk:delay:{value}") for value in values[:3]]]
    rows.append([InlineKeyboardButton(text=f"{value}s", callback_data=f"bulk:delay:{value}") for value in values[3:]])
    rows.append([InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bulk_limit_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="All", callback_data="bulk:limit:all")],
        [InlineKeyboardButton(text="10", callback_data="bulk:limit:10"), InlineKeyboardButton(text="25", callback_data="bulk:limit:25")],
        [InlineKeyboardButton(text="50", callback_data="bulk:limit:50"), InlineKeyboardButton(text="100", callback_data="bulk:limit:100")],
        [InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bulk_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Start", callback_data="bulk:start")],
            [InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")],
        ]
    )


def bulk_running_keyboard(paused: bool) -> InlineKeyboardMarkup:
    rows = []
    if paused:
        rows.append([InlineKeyboardButton(text="Resume", callback_data="bulk:resume")])
    else:
        rows.append([InlineKeyboardButton(text="Pause", callback_data="bulk:pause")])
    rows.append([InlineKeyboardButton(text="Stop", callback_data="bulk:stop")])
    rows.append([InlineKeyboardButton(text="❌ Tutup", callback_data="bulk:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def add_choice_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Queue All Mutual", callback_data="add_all")],
            [InlineKeyboardButton(text="Queue Active7", callback_data="add_active7")],
            [InlineKeyboardButton(text="Instant All Mutual", callback_data="add_instant_all")],
            [InlineKeyboardButton(text="Instant Active30", callback_data="add_instant_active30")],
            [InlineKeyboardButton(text="Instant Active7", callback_data="add_instant_active7")],
            [InlineKeyboardButton(text="Cancel", callback_data="flow:cancel")],
        ]
    )


def broadcast_target_keyboard(phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="1. Semua kontak", callback_data=f"bc:all:{phone}")],
            [InlineKeyboardButton(text="2. Kontak mutual", callback_data=f"bc:mutual:{phone}")],
            [InlineKeyboardButton(text="3. Aktif 7 hari", callback_data=f"bc:active7:{phone}")],
            [InlineKeyboardButton(text="Cancel", callback_data="bc:cancel")],
        ]
    )


def broadcast_status_keyboard(job_id: int, phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Refresh", callback_data=f"bc_job:{job_id}")],
            [InlineKeyboardButton(text="Back", callback_data=f"bc:back:{phone}")],
        ]
    )


def add_members_status_keyboard(job_id: int, phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Refresh", callback_data=f"add_job:{job_id}")],
            [InlineKeyboardButton(text="Back", callback_data=f"add:back:{phone}")],
        ]
    )


def jobs_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Refresh", callback_data="jobs:refresh")],
            [InlineKeyboardButton(text="Back", callback_data="accounts:0")],
        ]
    )


def delete_chats_confirm_keyboard(phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Konfirmasi", callback_data=f"menu_delete_chats_confirm:{phone}")],
            [InlineKeyboardButton(text="Batal", callback_data=f"menu_delete_chats_cancel:{phone}")],
        ]
    )


def delete_chats_result_keyboard(phone: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Kembali ke Akun", callback_data=f"menu_delete_chats_back:{phone}")],
        ]
    )


def auto_broadcast_keyboard(has_payload: bool, enabled: bool) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="Set Teks", callback_data="ab:set_text")],
        [InlineKeyboardButton(text="Set Foto + Caption", callback_data="ab:set_photo")],
        [InlineKeyboardButton(text="Preview", callback_data="ab:preview")],
    ]
    if has_payload:
        rows.append([InlineKeyboardButton(text="Disable" if enabled else "Enable", callback_data="ab:toggle")])
        rows.append([InlineKeyboardButton(text="Clear", callback_data="ab:clear")])
    rows.append([InlineKeyboardButton(text="Back", callback_data="ab:close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def auto_add_keyboard(config: dict | None, enabled: bool) -> InlineKeyboardMarkup:
    has_config = bool(config)
    target_mode = AddMembersService.normalize_auto_add_mode((config or {}).get("target_mode"))
    rows = [
        [InlineKeyboardButton(text="Set Group", callback_data="aa:set_group")],
        [InlineKeyboardButton(text=f"Pilih Target ({AddMembersService.describe_auto_add_mode(target_mode)})", callback_data="aa:choose_mode")],
        [InlineKeyboardButton(text="Preview", callback_data="aa:preview")],
    ]
    if has_config:
        rows.append([InlineKeyboardButton(text="Disable" if enabled else "Enable", callback_data="aa:toggle")])
        rows.append([InlineKeyboardButton(text="Clear", callback_data="aa:clear")])
    rows.append([InlineKeyboardButton(text="Back", callback_data="aa:close")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def auto_add_target_keyboard(selected_mode: str) -> InlineKeyboardMarkup:
    selected_mode = AddMembersService.normalize_auto_add_mode(selected_mode)

    def _label(mode: str, text: str) -> str:
        return f"• {text}" if selected_mode == mode else text

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=_label("mutual", "Semua Mutual"), callback_data="aa:mode:mutual")],
            [InlineKeyboardButton(text=_label("active7", "Mutual 7Hari"), callback_data="aa:mode:active7")],
            [InlineKeyboardButton(text=_label("active30", "Mutual 30Hari"), callback_data="aa:mode:active30")],
            [InlineKeyboardButton(text="Back", callback_data="aa:preview")],
        ]
    )


def render_auto_broadcast_payload(payload: dict | None) -> str:
    if not payload:
        return "Auto Broadcast\nStatus: belum diatur"
    enabled = bool(payload.get("enabled", False))
    if payload.get("type") == "photo":
        return (
            "Auto Broadcast\n"
            f"Status: {'enabled' if enabled else 'disabled'}\n"
            "Type: photo\n"
            f"Caption: {payload.get('caption', '')}\n"
            f"Updated by: {payload.get('updated_by', '-')}"
        )
    return (
        "Auto Broadcast\n"
        f"Status: {'enabled' if enabled else 'disabled'}\n"
        "Type: text\n"
        f"Text: {payload.get('text', '')}\n"
        f"Updated by: {payload.get('updated_by', '-')}"
    )


def render_auto_add_config(config: dict | None) -> str:
    if not config:
        return "Auto Add To Group\nStatus: belum diatur"
    enabled = bool(config.get("enabled", False))
    return (
        "Auto Add To Group\n"
        f"Status: {'enabled' if enabled else 'disabled'}\n"
        f"Group: {config.get('group_ref', '-')}\n"
        f"Target: {AddMembersService.describe_auto_add_mode(config.get('target_mode'))}\n"
        f"Updated by: {config.get('updated_by', '-')}\n"
        f"Updated at: {config.get('updated_at', '-')}"
    )


def render_account_detail(details: dict) -> str:
    return (
        "📱 <b>Akun aktif</b>\n"
        f"Nomor: <code>{details['phone']}</code>\n"
        f"Two-Factor Password: <code>{details.get('two_factor_password') or '-'}</code>\n"
        f"Jumlah Kontak: <code>{details['contact_count'] if details['contact_count'] is not None else '-'}</code>\n"
        f"Mutual: <code>{details['mutual_count'] if details['mutual_count'] is not None else '-'}</code>\n"
        f"Non-Mutual: <code>{details['non_mutual_count'] if details['non_mutual_count'] is not None else '-'}</code>\n"
        f"Kode Verifikasi: <code>{details['latest_otp'] or '-'}</code>\n\n"
        "Pilih menu:"
    )


def render_delete_chats_confirm(phone: str) -> str:
    return (
        "🧹 <b>Konfirmasi Hapus Chat</b>\n"
        f"Akun: <code>{phone}</code>\n\n"
        "Semua chat akan dihapus untuk Anda saja.\n"
        "Ini mencakup private chat, grup, channel, dan chat OTP seperti <code>777000</code>.\n\n"
        "Lanjutkan?"
    )


def render_delete_chats_result(summary: dict) -> str:
    lines = [
        "🧹 <b>Hapus Chat Selesai</b>",
        f"Akun: <code>{summary.get('phone', '-')}</code>",
        f"Total dialog: <code>{summary.get('total', 0)}</code>",
        f"Berhasil dihapus: <code>{summary.get('deleted', 0)}</code>",
        f"Gagal dihapus: <code>{summary.get('failed', 0)}</code>",
    ]
    if summary.get("last_error"):
        lines.append(f"Error terakhir: <code>{summary['last_error']}</code>")
    return "\n".join(lines)


def render_bulk_progress(job: dict) -> str:
    summary = job.get("result_summary") or {}
    return (
        "Bulk Broadcast status\n"
        f"State: <code>{summary.get('state', job['status']).upper()}</code>\n"
        f"Current account: <code>{summary.get('current_account_index', 0)}/{summary.get('total_accounts', 0)}</code>\n"
        f"Sent: <code>{summary.get('sent', 0)}</code>\n"
        f"Failed: <code>{summary.get('failed', 0)}</code>"
    )


def render_single_broadcast_progress(job: dict) -> str:
    summary = job.get("result_summary") or {}
    payload = job.get("payload") or {}
    state = summary.get("state", job["status"]).upper()
    if state == "DONE":
        title = "✅ Broadcast selesai!"
    elif state == "FAILED":
        title = "❌ Broadcast gagal"
    elif state in {"RUNNING", "WAITING_FLOOD"} and summary.get("current", 0) <= 1:
        title = "📣 Broadcast dimulai"
    else:
        title = "📣 Broadcast Progress"
    lines = [
        title,
        f"👤 Akun: <code>{summary.get('phone', payload.get('phone', '-'))}</code>",
        f"Mode: <code>{summary.get('target_mode', payload.get('target_mode', 'mutual'))}</code>",
        f"Target: <code>{summary.get('current', 0)}/{summary.get('total', 0)}</code>",
        f"✅ Sent: <code>{summary.get('sent', 0)}</code>",
        f"❌ Failed: <code>{summary.get('failed', 0)}</code>",
        f"⚠️ Skipped: <code>{summary.get('skipped', 0)}</code>",
        f"➡️ Current: <code>{summary.get('current_target', '-')}</code>",
        f"State: <code>{state}</code>",
    ]
    if summary.get("wait_seconds") is not None:
        lines.append(f"⏳ FloodWait {summary['wait_seconds']}s... menunggu penuh lalu lanjut...")
    if summary.get("error"):
        lines.append(f"Error: <code>{summary['error']}</code>")
    return "\n".join(lines)


def render_add_members_progress(job: dict) -> str:
    summary = job.get("result_summary") or {}
    payload = job.get("payload") or {}
    state = summary.get("state", job["status"]).upper()
    if state == "DONE":
        return "\n".join(
            [
                "✅ Selesai!",
                f"👤 Akun: <code>{summary.get('phone', payload.get('phone', '-'))}</code>",
                f"🎯 Grup: <code>{summary.get('group', payload.get('group', '-'))}</code>",
                f"Total: <code>{summary.get('total', 0)}</code>",
                f"✅ Success: <code>{summary.get('success', 0)}</code>",
                f"⚠️ Skipped: <code>{summary.get('skipped', 0)}</code>",
                f"❌ Failed: <code>{summary.get('failed', 0)}</code>",
            ]
        )
    if state == "FAILED":
        return "\n".join(
            [
                f"❌ Job gagal: <code>{summary.get('note', '-')}</code>",
                f"👤 Akun: <code>{summary.get('phone', payload.get('phone', '-'))}</code>",
                f"🎯 Grup: <code>{summary.get('group', payload.get('group', '-'))}</code>",
                f"Total: <code>{summary.get('total', 0)}</code>",
                f"✅ Success: <code>{summary.get('success', 0)}</code>",
                f"⚠️ Skipped: <code>{summary.get('skipped', 0)}</code>",
                f"❌ Failed: <code>{summary.get('failed', 0)}</code>",
            ]
        )
    lines = [
        "📌 Add Mutual Progress",
        f"👤 Akun: <code>{summary.get('phone', payload.get('phone', '-'))}</code>",
        f"🎯 Grup: <code>{summary.get('group', payload.get('group', '-'))}</code>",
        f"Total: <code>{summary.get('current', 0)}/{summary.get('total', 0)}</code>",
        f"✅ Success: <code>{summary.get('success', 0)}</code>",
        f"⚠️ Skipped: <code>{summary.get('skipped', 0)}</code>",
        f"❌ Failed: <code>{summary.get('failed', 0)}</code>",
        f"➡️ Current: <code>{summary.get('current_user', '-')}</code>",
    ]
    if summary.get("note"):
        lines.append(f"📝 Note: <code>{summary['note']}</code>")
    return "\n".join(lines)


def render_jobs_summary(broadcast_jobs: list[dict], bulk_jobs: list[dict], add_jobs: list[dict]) -> str:
    lines = ["Job Monitor"]
    lines.append("")
    lines.append("Broadcast Jobs:")
    if not broadcast_jobs:
        lines.append("- none")
    else:
        for job in broadcast_jobs:
            summary = job.get("result_summary") or {}
            payload = job.get("payload") or {}
            lines.append(
                f"- #{job['id']} {job['status']} account={payload.get('phone', '-')} "
                f"mode={summary.get('target_mode', payload.get('target_mode', 'mutual'))} "
                f"sent={summary.get('sent', 0)} failed={summary.get('failed', 0)} skipped={summary.get('skipped', 0)}"
            )
    lines.append("")
    lines.append("Bulk Jobs:")
    if not bulk_jobs:
        lines.append("- none")
    else:
        for job in bulk_jobs:
            summary = job.get("result_summary") or {}
            lines.append(
                f"- #{job['id']} {job['status']} sent={summary.get('sent', 0)} failed={summary.get('failed', 0)}"
            )
    lines.append("")
    lines.append("Add Member Jobs:")
    if not add_jobs:
        lines.append("- none")
    else:
        for job in add_jobs:
            summary = job.get("result_summary") or {}
            payload = job.get("payload") or {}
            lines.append(
                f"- #{job['id']} {job['status']} account={payload.get('phone', '-')} success={summary.get('success', 0)} failed={summary.get('failed', 0)} skipped={summary.get('skipped', 0)}"
            )
    return "\n".join(lines)


def parse_account_range(raw: str, accounts: list[dict]) -> list[str]:
    raw = raw.strip().lower()
    phones = [account["phone"] for account in accounts]
    if raw in {"all", "semua"}:
        return phones
    if raw.isdigit():
        index = int(raw)
        if index < 1 or index > len(phones):
            raise ValueError(f"Akun maksimal {len(phones)}.")
        return [phones[index - 1]]
    match = RANGE_RE.match(raw)
    if not match:
        raise ValueError("Format range salah. Pakai `all` atau `1-20`.")
    start = int(match.group(1))
    end = int(match.group(2))
    if start < 1 or end < start or end > len(phones):
        raise ValueError(f"Akun maksimal {len(phones)}.")
    return phones[start - 1:end]


async def show_accounts_list(
    message: Message,
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
    view: str = "all",
) -> None:
    admin_state.set_step(message.from_user.id, None, accounts_page=0, accounts_view=view)
    accounts = await load_accounts_for_view(runtime_service, view)
    if not accounts:
        await message.answer("No accounts available.")
        return
    await message.answer(
        render_accounts_title(accounts, 0, view),
        reply_markup=build_accounts_keyboard(accounts, 0, view),
    )


async def handle_dead_account(
    callback: CallbackQuery,
    phone: str,
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    state = admin_state.get(callback.from_user.id)
    accounts_page = int(state.data.get("accounts_page", 0))
    accounts_view = str(state.data.get("accounts_view", "all"))
    await runtime_service.delete_account(phone)
    accounts = await load_accounts_for_view(runtime_service, accounts_view)
    if not accounts:
        page = 0
        await safe_edit_text(
            callback.message,
            "No valid accounts found after filtering." if accounts_view == "filtered" else "No accounts available.",
            reply_markup=build_accounts_keyboard([], 0, accounts_view),
        )
    else:
        max_page = max(0, ceil(len(accounts) / PAGE_SIZE) - 1)
        page = min(accounts_page, max_page)
        await safe_edit_text(
            callback.message,
            render_accounts_title(accounts, page, accounts_view),
            reply_markup=build_accounts_keyboard(accounts, page, accounts_view),
        )
    admin_state.set_step(callback.from_user.id, None, accounts_page=page, accounts_view=accounts_view)
    await callback.answer("taddempe ii boskku", show_alert=True)


@router.message(Command("start"))
async def handle_start(
    message: Message,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(message.from_user.id, admin_ids):
        await message.answer("Unauthorized.")
        return
    await show_accounts_list(message, runtime_service, admin_state, "all")


@router.message(Command("jobs"))
async def handle_jobs(message: Message, admin_ids: set[int], store: AccountStore) -> None:
    if not is_admin(message.from_user.id, admin_ids):
        await message.answer("Unauthorized.")
        return
    broadcast_jobs = await store.list_recent_broadcast_jobs()
    bulk_jobs = await store.list_recent_bulk_jobs()
    add_jobs = await store.list_recent_add_member_jobs()
    await message.answer(render_jobs_summary(broadcast_jobs, bulk_jobs, add_jobs), reply_markup=jobs_keyboard())


@router.message(Command("autobroadcast"))
async def handle_auto_broadcast_menu(
    message: Message,
    admin_ids: set[int],
    broadcasts: BroadcastService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(message.from_user.id, admin_ids):
        await message.answer("Unauthorized.")
        return
    admin_state.set_step(message.from_user.id, None)
    payload = await broadcasts.get_auto_broadcast_payload()
    enabled = await broadcasts.is_auto_broadcast_enabled()
    await message.answer(
        render_auto_broadcast_payload(payload),
        reply_markup=auto_broadcast_keyboard(bool(payload), enabled),
    )


@router.message(Command("autoadd"))
async def handle_auto_add_menu(
    message: Message,
    admin_ids: set[int],
    add_members: AddMembersService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(message.from_user.id, admin_ids):
        await message.answer("Unauthorized.")
        return
    admin_state.set_step(message.from_user.id, None)
    config = await add_members.get_auto_add_config()
    enabled = await add_members.is_auto_add_enabled()
    await message.answer(
        render_auto_add_config(config),
        reply_markup=auto_add_keyboard(config, enabled),
    )


@router.message(Command("accounts"))
async def handle_accounts(
    message: Message,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(message.from_user.id, admin_ids):
        await message.answer("Unauthorized.")
        return
    await show_accounts_list(message, runtime_service, admin_state, "all")


@router.callback_query(F.data.startswith("accounts:"))
async def handle_accounts_page(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    parts = callback.data.split(":")
    page = int(parts[1])
    view = parts[2] if len(parts) > 2 else "all"
    if view == "expired":
        view = "filtered"
    admin_state.set_step(callback.from_user.id, admin_state.get(callback.from_user.id).step, accounts_page=page, accounts_view=view)
    accounts = await load_accounts_for_view(runtime_service, view)
    if not accounts:
        await safe_edit_text(
            callback.message,
            "No valid accounts found after filtering." if view == "filtered" else "No accounts available.",
            reply_markup=build_accounts_keyboard([], 0, view),
        )
        await callback.answer()
        return
    await safe_edit_text(
        callback.message,
        render_accounts_title(accounts, page, view),
        reply_markup=build_accounts_keyboard(accounts, page, view),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("accounts_filter:"))
async def handle_accounts_filter(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    parts = callback.data.split(":")
    page = int(parts[1])
    removed = await runtime_service.purge_expired_accounts()
    view = "all"
    admin_state.set_step(callback.from_user.id, admin_state.get(callback.from_user.id).step, accounts_page=page, accounts_view=view)
    accounts = await load_accounts_for_view(runtime_service, view)
    if not accounts:
        await safe_edit_text(
            callback.message,
            "No accounts available.",
            reply_markup=build_accounts_keyboard([], 0, view),
        )
        admin_state.set_step(callback.from_user.id, None, accounts_page=0, accounts_view=view)
        await callback.answer(f"{removed} akun taddempe bossku")
        return
    max_page = max(0, ceil(len(accounts) / PAGE_SIZE) - 1)
    page = min(page, max_page)
    await safe_edit_text(
        callback.message,
        render_accounts_title(accounts, page, view),
        reply_markup=build_accounts_keyboard(accounts, page, view),
    )
    admin_state.set_step(callback.from_user.id, None, accounts_page=page, accounts_view=view)
    await callback.answer(f"{removed} akun taddempe bossku")


@router.callback_query(F.data.startswith("acct:"))
async def handle_account_detail(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    state = admin_state.get(callback.from_user.id)
    accounts_page = int(state.data.get("accounts_page", 0))
    accounts_view = str(state.data.get("accounts_view", "all"))
    account = next((item for item in await runtime_service.list_accounts() if item["phone"] == phone), None)
    if not account or await runtime_service.is_account_expired(account):
        await handle_dead_account(callback, phone, runtime_service, admin_state)
        return
    admin_state.set_step(
        callback.from_user.id,
        "ACCOUNT_MENU",
        account_phone=phone,
        accounts_page=accounts_page,
        accounts_view=accounts_view,
    )
    details = await runtime_service.get_account_details(phone)
    await callback.message.edit_text(render_account_detail(details), reply_markup=build_account_actions(phone), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("acct_reset:"))
async def handle_account_reset(callback: CallbackQuery, admin_ids: set[int], runtime_service: AccountRuntimeService) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    try:
        await runtime_service.reset_authorizations(phone)
        await callback.answer("Other sessions reset")
    except Exception as exc:
        await callback.answer(f"Failed: {exc}", show_alert=True)


@router.callback_query(F.data.startswith("menu_bulk_broadcast:"))
async def handle_bulk_entry(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    broadcasts: BroadcastService,
    store: AccountStore,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    active = await store.get_active_bulk_job()
    if active and active["status"] in {"running", "paused"}:
        await callback.answer("Bulk sedang berjalan")
        await callback.message.edit_text(
            render_bulk_progress(active),
            reply_markup=bulk_running_keyboard(active["status"] == "paused"),
            parse_mode="HTML",
        )
        return
    accounts = await runtime_service.list_accounts()
    if not accounts:
        await callback.answer("Tidak ada akun untuk bulk broadcast.", show_alert=True)
        return
    admin_state.set_step(callback.from_user.id, "BULK_WAIT_PAYLOAD", page=int(callback.data.split(":")[1]), all_phones=[a["phone"] for a in accounts])
    await callback.message.edit_text(
        f"Bulk Broadcast\nAkun tersedia: {len(accounts)}\nKlik tombol di bawah lalu kirim payload.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Create", callback_data="bulk:create")],
            [InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")],
        ]),
    )
    await callback.answer()


@router.callback_query(F.data == "bulk:create")
async def handle_bulk_create(callback: CallbackQuery, admin_ids: set[int], admin_state: AdminStateStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    admin_state.set_step(callback.from_user.id, "BULK_WAIT_PAYLOAD")
    await callback.message.edit_text(
        "Kirim payload bulk berupa teks atau foto + caption.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")]]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bulk:delay:"))
async def handle_bulk_delay(callback: CallbackQuery, admin_ids: set[int], admin_state: AdminStateStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    if state.step != "BULK_WAIT_DELAY":
        await callback.answer("Bulk not waiting for delay", show_alert=True)
        return
    seconds = int(callback.data.split(":")[2])
    admin_state.set_step(callback.from_user.id, "BULK_WAIT_RANGE", delay_ms=seconds * 1000)
    await callback.message.edit_text(
        "Ketik range akun untuk bulk.\nContoh: all atau 1-20",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="bulk:cancel")]]),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bulk:limit:"))
async def handle_bulk_limit(callback: CallbackQuery, admin_ids: set[int], admin_state: AdminStateStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    if state.step != "BULK_WAIT_LIMIT":
        await callback.answer("Bulk not waiting for limit", show_alert=True)
        return
    value = callback.data.split(":")[2]
    admin_state.set_step(callback.from_user.id, "BULK_CONFIRM", limit_per_account=value)
    await callback.message.edit_text(
        "Bulk confirm\n"
        f"Payload: <code>{state.data.get('payload', {}).get('type', 'text')}</code>\n"
        f"Delay: <code>{state.data['delay_ms']} ms</code>\n"
        f"Accounts: <code>{len(state.data['phones'])}</code>\n"
        f"Limit/account: <code>{value}</code>",
        reply_markup=bulk_confirm_keyboard(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "bulk:start")
async def handle_bulk_start(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    broadcasts: BroadcastService,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    if state.step != "BULK_CONFIRM":
        await callback.answer("Bulk not ready", show_alert=True)
        return
    bulk_id = await broadcasts.create_bulk_job(
        {
            "phones": state.data["phones"],
            "payload": state.data["payload"],
            "delay_ms": state.data["delay_ms"],
            "limit_per_account": state.data["limit_per_account"],
            "account_range": state.data.get("account_range", "all"),
        }
    )
    admin_state.set_step(callback.from_user.id, "BULK_RUNNING", bulk_job_id=bulk_id)
    await callback.message.edit_text(
        "Bulk started.\nUse the controls below.",
        reply_markup=bulk_running_keyboard(False),
    )
    await callback.answer("Started")


@router.callback_query(F.data == "bulk:pause")
async def handle_bulk_pause(callback: CallbackQuery, admin_ids: set[int], store: AccountStore, broadcasts: BroadcastService) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    active = await store.get_active_bulk_job()
    if not active:
        await callback.answer("No active bulk job", show_alert=True)
        return
    await broadcasts.pause_bulk_job(active["id"])
    active = await store.get_active_bulk_job()
    await callback.message.edit_text(render_bulk_progress(active), reply_markup=bulk_running_keyboard(True), parse_mode="HTML")
    await callback.answer("Bulk di-pause")


@router.callback_query(F.data == "bulk:resume")
async def handle_bulk_resume(callback: CallbackQuery, admin_ids: set[int], store: AccountStore, broadcasts: BroadcastService) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    active = await store.get_active_bulk_job()
    if not active:
        await callback.answer("No active bulk job", show_alert=True)
        return
    await broadcasts.resume_bulk_job(active["id"])
    active = await store.get_active_bulk_job()
    await callback.message.edit_text(render_bulk_progress(active), reply_markup=bulk_running_keyboard(False), parse_mode="HTML")
    await callback.answer("Bulk dilanjutkan")


@router.callback_query(F.data == "bulk:stop")
async def handle_bulk_stop(callback: CallbackQuery, admin_ids: set[int], store: AccountStore, broadcasts: BroadcastService) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    active = await store.get_active_bulk_job()
    if not active:
        await callback.answer("No active bulk job", show_alert=True)
        return
    await broadcasts.stop_bulk_job(active["id"])
    await callback.answer("Stop diminta")


@router.callback_query(F.data == "bulk:cancel")
async def handle_bulk_cancel(callback: CallbackQuery, admin_ids: set[int], admin_state: AdminStateStore, runtime_service: AccountRuntimeService) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    admin_state.clear(callback.from_user.id)
    accounts = await runtime_service.list_accounts()
    if not accounts:
        await callback.message.edit_text("No accounts available.")
    else:
        await callback.message.edit_text(
            f"Accounts: {len(accounts)} total, page 1/{max(1, ceil(len(accounts) / PAGE_SIZE))}",
            reply_markup=build_accounts_keyboard(accounts, 0),
        )
    await callback.answer("Bulk dibatalkan")


@router.callback_query(F.data.startswith("menu_add_group:"))
async def handle_add_group_entry(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    store: AccountStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    active = await store.get_latest_add_member_job(phone)
    if active and active["status"] in {"queued", "processing"}:
        await callback.message.edit_text(
            render_add_members_progress(active),
            reply_markup=add_members_status_keyboard(active["id"], phone),
            parse_mode="HTML",
        )
        await callback.answer("Add-members sedang berjalan")
        return
    admin_state.set_step(callback.from_user.id, "WAIT_GROUP", phone=phone)
    await callback.message.edit_text(
        "🔗 Kirim link atau username grup:",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="flow:cancel")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("menu_broadcast:"))
async def handle_broadcast_entry(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    store: AccountStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    active = await store.get_latest_broadcast_job(phone)
    if active and active["status"] in {"queued", "processing"}:
        await callback.message.edit_text(
            render_single_broadcast_progress(active),
            reply_markup=broadcast_status_keyboard(active["id"], phone),
            parse_mode="HTML",
        )
        await callback.answer("Broadcast sedang berjalan")
        return
    admin_state.set_step(callback.from_user.id, "WAIT_BROADCAST_MESSAGE", phone=phone)
    await callback.message.edit_text(
        "📣 Kirim pesan yang ingin di-broadcast\n(Bisa teks atau foto + caption)",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="bc:cancel")]]
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("menu_back:"))
async def handle_menu_back(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    page = int(state.data.get("accounts_page", 0))
    view = str(state.data.get("accounts_view", "all"))
    accounts = await load_accounts_for_view(runtime_service, view)
    if not accounts:
        await safe_edit_text(
            callback.message,
            "No valid accounts found after filtering." if view == "filtered" else "No accounts available.",
            reply_markup=build_accounts_keyboard([], 0, view),
        )
    else:
        max_page = max(0, ceil(len(accounts) / PAGE_SIZE) - 1)
        page = min(page, max_page)
        await safe_edit_text(
            callback.message,
            render_accounts_title(accounts, page, view),
            reply_markup=build_accounts_keyboard(accounts, page, view),
        )
    admin_state.set_step(callback.from_user.id, None, accounts_page=page, accounts_view=view)
    await callback.answer()


@router.callback_query(F.data.startswith("menu_logout_others:"))
async def handle_menu_logout_others(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    try:
        await runtime_service.reset_authorizations(phone)
        details = await runtime_service.get_account_details(phone)
        await callback.message.edit_text(
            render_account_detail(details),
            reply_markup=build_account_actions(phone),
            parse_mode="HTML",
        )
        await callback.answer("Sesi lain berhasil dihapus")
    except Exception as exc:
        await callback.answer(f"Gagal: {exc}", show_alert=True)


@router.callback_query(F.data.startswith("menu_delete_chats:"))
async def handle_menu_delete_chats(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    account = next((item for item in await runtime_service.list_accounts() if item["phone"] == phone), None)
    if not account or await runtime_service.is_account_expired(account):
        await handle_dead_account(callback, phone, runtime_service, admin_state)
        return
    state = admin_state.get(callback.from_user.id)
    admin_state.set_step(
        callback.from_user.id,
        "WAIT_DELETE_CHATS_CONFIRM",
        phone=phone,
        accounts_page=int(state.data.get("accounts_page", 0)),
        accounts_view=str(state.data.get("accounts_view", "all")),
    )
    await callback.message.edit_text(
        render_delete_chats_confirm(phone),
        reply_markup=delete_chats_confirm_keyboard(phone),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("menu_delete_chats_confirm:"))
async def handle_menu_delete_chats_confirm(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    account = next((item for item in await runtime_service.list_accounts() if item["phone"] == phone), None)
    if not account or await runtime_service.is_account_expired(account):
        await handle_dead_account(callback, phone, runtime_service, admin_state)
        return
    await callback.message.edit_text(
        f"🧹 Menghapus semua chat untuk <code>{phone}</code>...",
        parse_mode="HTML",
    )
    try:
        summary = await runtime_service.delete_all_chats(phone)
    except ExpiredAccountError:
        await handle_dead_account(callback, phone, runtime_service, admin_state)
        return
    except Exception as exc:
        await callback.message.edit_text(
            render_delete_chats_result({"phone": phone, "total": 0, "deleted": 0, "failed": 1, "last_error": str(exc)}),
            reply_markup=delete_chats_result_keyboard(phone),
            parse_mode="HTML",
        )
        await callback.answer("Gagal", show_alert=True)
        return
    await callback.message.edit_text(
        render_delete_chats_result(summary),
        reply_markup=delete_chats_result_keyboard(phone),
        parse_mode="HTML",
    )
    await callback.answer("Selesai")


@router.callback_query(F.data.startswith("menu_delete_chats_cancel:"))
@router.callback_query(F.data.startswith("menu_delete_chats_back:"))
async def handle_menu_delete_chats_back(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    account = next((item for item in await runtime_service.list_accounts() if item["phone"] == phone), None)
    if not account or await runtime_service.is_account_expired(account):
        await handle_dead_account(callback, phone, runtime_service, admin_state)
        return
    details = await runtime_service.get_account_details(phone)
    admin_state.set_step(callback.from_user.id, "ACCOUNT_MENU", account_phone=phone)
    await callback.message.edit_text(
        render_account_detail(details),
        reply_markup=build_account_actions(phone),
        parse_mode="HTML",
    )
    await callback.answer("Dibatalkan" if callback.data.startswith("menu_delete_chats_cancel:") else "Kembali")


@router.callback_query(F.data.startswith("menu_set2fa:"))
async def handle_menu_set2fa(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 1)[1]
    await callback.answer("Mengatur 2FA ke 0707...")
    try:
        result = await runtime_service.set_2fa_0707(phone)
        if result["success"]:
            details = await runtime_service.get_account_details(phone)
            admin_state.set_step(callback.from_user.id, "ACCOUNT_MENU", account_phone=phone)
            await callback.message.edit_text(
                render_account_detail(details),
                reply_markup=build_account_actions(phone),
                parse_mode="HTML",
            )
            await callback.message.answer(f'2FA untuk {phone} berhasil diatur ke "0707".')
            return
        if result.get("needs_current_password"):
            admin_state.set_step(callback.from_user.id, "WAIT_SET2FA_OLD_PASSWORD", phone=phone)
            await callback.message.answer(
                f'2FA lama terdeteksi untuk {phone}.\nKirim password lama akun ini untuk lanjut, atau ketik BATAL.'
            )
            return
        await callback.message.answer(f'Gagal mengatur 2FA untuk {phone}: {result["error"]}')
    except Exception as exc:
        await callback.message.answer(f"Terjadi kesalahan saat mengatur 2FA: {exc}")


@router.callback_query(F.data == "flow:cancel")
async def handle_flow_cancel(callback: CallbackQuery, admin_ids: set[int], admin_state: AdminStateStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    admin_state.clear(callback.from_user.id)
    await callback.answer("Cancelled")


@router.callback_query(F.data == "jobs:refresh")
async def handle_jobs_refresh(callback: CallbackQuery, admin_ids: set[int], store: AccountStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    broadcast_jobs = await store.list_recent_broadcast_jobs()
    bulk_jobs = await store.list_recent_bulk_jobs()
    add_jobs = await store.list_recent_add_member_jobs()
    await callback.message.edit_text(
        render_jobs_summary(broadcast_jobs, bulk_jobs, add_jobs),
        reply_markup=jobs_keyboard(),
    )
    await callback.answer("Refreshed")


@router.callback_query(F.data.startswith("ab:"))
async def handle_auto_broadcast_callbacks(
    callback: CallbackQuery,
    admin_ids: set[int],
    broadcasts: BroadcastService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    payload = await broadcasts.get_auto_broadcast_payload()
    enabled = await broadcasts.is_auto_broadcast_enabled()
    if action == "set_text":
        admin_state.set_step(callback.from_user.id, "WAIT_AUTO_BROADCAST_TEXT")
        await safe_edit_text(
            callback.message,
            "Kirim teks untuk auto-broadcast mutual.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="ab:close")]]),
        )
        await callback.answer()
        return
    if action == "set_photo":
        admin_state.set_step(callback.from_user.id, "WAIT_AUTO_BROADCAST_PHOTO")
        await safe_edit_text(
            callback.message,
            "Kirim foto dengan caption untuk auto-broadcast mutual.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="ab:close")]]),
        )
        await callback.answer()
        return
    if action == "preview":
        if payload and payload.get("type") == "photo":
            try:
                preview_media = payload.get("file_id") or payload.get("file_url")
                if preview_media:
                    await callback.message.answer_photo(preview_media, caption=payload.get("caption") or "")
            except TelegramBadRequest:
                pass
        await safe_edit_text(
            callback.message,
            render_auto_broadcast_payload(payload),
            reply_markup=auto_broadcast_keyboard(bool(payload), enabled),
        )
        await callback.answer()
        return
    if action == "toggle":
        if not payload:
            await callback.answer("Payload belum diatur", show_alert=True)
            return
        payload = await broadcasts.set_auto_broadcast_enabled(not enabled)
        enabled = await broadcasts.is_auto_broadcast_enabled()
        await safe_edit_text(
            callback.message,
            render_auto_broadcast_payload(payload),
            reply_markup=auto_broadcast_keyboard(True, enabled),
        )
        await callback.answer("Enabled" if enabled else "Disabled")
        return
    if action == "clear":
        await broadcasts.clear_auto_broadcast_payload()
        admin_state.clear(callback.from_user.id)
        await safe_edit_text(
            callback.message,
            render_auto_broadcast_payload(None),
            reply_markup=auto_broadcast_keyboard(False, False),
        )
        await callback.answer("Cleared")
        return
    if action == "close":
        admin_state.clear(callback.from_user.id)
        await safe_edit_text(
            callback.message,
            render_auto_broadcast_payload(payload),
            reply_markup=auto_broadcast_keyboard(bool(payload), enabled),
        )
        await callback.answer("Closed")


@router.callback_query(F.data.startswith("aa:"))
async def handle_auto_add_callbacks(
    callback: CallbackQuery,
    admin_ids: set[int],
    add_members: AddMembersService,
    admin_state: AdminStateStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    config = await add_members.get_auto_add_config()
    enabled = await add_members.is_auto_add_enabled()
    if action == "set_group":
        admin_state.set_step(callback.from_user.id, "WAIT_AUTO_ADD_GROUP")
        await safe_edit_text(
            callback.message,
            "Kirim link atau username grup untuk auto-add.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="aa:close")]]),
        )
        await callback.answer()
        return
    if action == "choose_mode":
        await safe_edit_text(
            callback.message,
            "Pilih target kontak mutual untuk auto-add:",
            reply_markup=auto_add_target_keyboard((config or {}).get("target_mode", "mutual")),
        )
        await callback.answer()
        return
    if action.startswith("mode:"):
        if not config:
            await callback.answer("Group belum diatur", show_alert=True)
            return
        mode = action.split(":", 1)[1]
        config = await add_members.set_auto_add_target_mode(mode, callback.from_user.id)
        enabled = await add_members.is_auto_add_enabled()
        await safe_edit_text(
            callback.message,
            render_auto_add_config(config),
            reply_markup=auto_add_keyboard(config, enabled),
        )
        await callback.answer(f"Target: {AddMembersService.describe_auto_add_mode(mode)}")
        return
    if action == "preview":
        await safe_edit_text(
            callback.message,
            render_auto_add_config(config),
            reply_markup=auto_add_keyboard(config, enabled),
        )
        await callback.answer()
        return
    if action == "toggle":
        if not config:
            await callback.answer("Group belum diatur", show_alert=True)
            return
        config = await add_members.set_auto_add_enabled(not enabled)
        enabled = await add_members.is_auto_add_enabled()
        await safe_edit_text(
            callback.message,
            render_auto_add_config(config),
            reply_markup=auto_add_keyboard(config, enabled),
        )
        await callback.answer("Enabled" if enabled else "Disabled")
        return
    if action == "clear":
        await add_members.clear_auto_add_config()
        admin_state.clear(callback.from_user.id)
        await safe_edit_text(
            callback.message,
            render_auto_add_config(None),
            reply_markup=auto_add_keyboard(None, False),
        )
        await callback.answer("Cleared")
        return
    if action == "close":
        admin_state.clear(callback.from_user.id)
        await safe_edit_text(
            callback.message,
            render_auto_add_config(config),
            reply_markup=auto_add_keyboard(config, enabled),
        )
        await callback.answer("Closed")


@router.callback_query(F.data.startswith("bc_job:"))
async def handle_broadcast_job_refresh(callback: CallbackQuery, admin_ids: set[int], store: AccountStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    job_id = int(callback.data.split(":")[1])
    job = await store.get_broadcast_job(job_id)
    if not job:
        await callback.answer("Broadcast job not found", show_alert=True)
        return
    phone = (job.get("payload") or {}).get("phone", "-")
    await callback.message.edit_text(
        render_single_broadcast_progress(job),
        reply_markup=broadcast_status_keyboard(job_id, phone),
        parse_mode="HTML",
    )
    await callback.answer("Refreshed")


@router.callback_query(F.data.startswith("add_job:"))
async def handle_add_job_refresh(callback: CallbackQuery, admin_ids: set[int], store: AccountStore) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    job_id = int(callback.data.split(":")[1])
    job = await store.get_add_member_job(job_id)
    if not job:
        await callback.answer("Add-members job not found", show_alert=True)
        return
    phone = (job.get("payload") or {}).get("phone", "-")
    await callback.message.edit_text(
        render_add_members_progress(job),
        reply_markup=add_members_status_keyboard(job_id, phone),
        parse_mode="HTML",
    )
    await callback.answer("Refreshed")


@router.callback_query(F.data == "bc:cancel")
async def handle_broadcast_cancel(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    runtime_service: AccountRuntimeService,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    phone = state.data.get("phone")
    admin_state.clear(callback.from_user.id)
    if phone:
        details = await runtime_service.get_account_details(phone)
        await callback.message.edit_text(
            render_account_detail(details),
            reply_markup=build_account_actions(phone),
            parse_mode="HTML",
        )
    else:
        accounts = await runtime_service.list_accounts()
        if not accounts:
            await callback.message.edit_text("No accounts available.")
        else:
            total_pages = max(1, ceil(len(accounts) / PAGE_SIZE))
            await callback.message.edit_text(
                f"Accounts: {len(accounts)} total, page 1/{total_pages}",
                reply_markup=build_accounts_keyboard(accounts, 0),
            )
    await callback.answer("Broadcast dibatalkan")


@router.callback_query(F.data.startswith("add:back:"))
async def handle_add_back(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 2)[2]
    details = await runtime_service.get_account_details(phone)
    await callback.message.edit_text(
        render_account_detail(details),
        reply_markup=build_account_actions(phone),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bc:back:"))
async def handle_broadcast_back(
    callback: CallbackQuery,
    admin_ids: set[int],
    runtime_service: AccountRuntimeService,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    phone = callback.data.split(":", 2)[2]
    details = await runtime_service.get_account_details(phone)
    await callback.message.edit_text(
        render_account_detail(details),
        reply_markup=build_account_actions(phone),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bc:"))
async def handle_broadcast_target_choice(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    broadcasts: BroadcastService,
    store: AccountStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    _, mode, phone = callback.data.split(":", 2)
    state = admin_state.get(callback.from_user.id)
    if state.step != "WAIT_BROADCAST_TARGET" or state.data.get("phone") != phone:
        await callback.answer("Broadcast flow not ready", show_alert=True)
        return

    mode_labels = {
        "all": "semua kontak",
        "mutual": "kontak mutual",
        "active7": "kontak aktif 7 hari",
    }
    job_id = await broadcasts.create_job(
        {
            "phone": phone,
            **state.data["payload"],
            "target_mode": mode,
        }
    )
    admin_state.clear(callback.from_user.id)
    await callback.message.answer(f"🚀 Broadcast ke {mode_labels.get(mode, mode)} dimulai")
    job = await store.get_broadcast_job(job_id)
    await callback.message.edit_text(
        render_single_broadcast_progress(job),
        reply_markup=broadcast_status_keyboard(job_id, phone),
        parse_mode="HTML",
    )
    await callback.answer("Broadcast dimulai")


@router.callback_query(F.data.in_({"add_all", "add_active7", "add_instant_all", "add_instant_active30", "add_instant_active7"}))
async def handle_add_choice(
    callback: CallbackQuery,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    add_members: AddMembersService,
    runtime_service: AccountRuntimeService,
    store: AccountStore,
) -> None:
    if not is_admin(callback.from_user.id, admin_ids):
        await callback.answer("Unauthorized", show_alert=True)
        return
    state = admin_state.get(callback.from_user.id)
    if state.step != "READY_ADD":
        await callback.answer("Add flow not ready", show_alert=True)
        return
    instant_modes = {
        "add_instant_all": ("mutual", "kontak mutual"),
        "add_instant_active30": ("active30", "kontak mutual aktif <=30 hari"),
        "add_instant_active7": ("active7", "kontak mutual aktif <=7 hari"),
    }
    if callback.data in instant_modes:
        state_key, label = instant_modes[callback.data]
        users = state.data[state_key]
        if not users:
            await callback.answer(f"Tidak ada {label} untuk di-add", show_alert=True)
            return
        try:
            await callback.message.answer("Memulai Invite Instant...")
            await callback.message.answer(f"Mengundang {len(users)} {label}...")
            result = await runtime_service.instant_add_members(state.data["phone"], state.data["group"], users)
            admin_state.clear(callback.from_user.id)
            await callback.message.answer(
                "Selesai!\n"
                f"Success: {result['success']}\n"
                f"Skipped: {result['skipped']}\n"
                f"Failed: {result['failed']}"
            )
            await callback.answer("Instant add done")
        except Exception as exc:
            await callback.answer(f"Instant add failed: {exc}", show_alert=True)
        return
    if callback.data == "__legacy_add_instant_all__":
        if not state.data["mutual"]:
            await callback.answer("❌ Tidak ada kontak mutual untuk di-add", show_alert=True)
            return
        try:
            await callback.message.answer("🚀 Memulai Invite Instant...")
            await callback.message.answer(f"⚡ Mengundang {len(state.data['mutual'])} kontak sekaligus...")
            result = await runtime_service.instant_add_members(state.data["phone"], state.data["group"], state.data["mutual"])
            admin_state.clear(callback.from_user.id)
            await callback.message.answer(
                f"✅ Selesai! Berhasil mengirim permintaan invite untuk {result['success']} kontak."
            )
            await callback.answer("Instant add done")
        except Exception as exc:
            await callback.answer(f"Instant add failed: {exc}", show_alert=True)
        return
    users = state.data["mutual"] if callback.data == "add_all" else state.data["active7"]
    job_id = await add_members.create_job({"phone": state.data["phone"], "group": state.data["group"], "users": users})
    admin_state.clear(callback.from_user.id)
    await callback.message.answer("🚀 Proses add kontak dimulai")
    await callback.message.answer(
        f"Queued add-members job #{job_id}\nAccount: {state.data['phone']}\nGroup: {state.data['group']}\nUsers: {len(users)}"
    )
    job = await store.get_add_member_job(job_id)
    await callback.message.answer(
        render_add_members_progress(job),
        reply_markup=add_members_status_keyboard(job_id, state.data["phone"]),
        parse_mode="HTML",
    )
    await callback.answer("Queued")


@router.message()
async def handle_admin_messages(
    message: Message,
    admin_ids: set[int],
    admin_state: AdminStateStore,
    runtime_service: AccountRuntimeService,
    broadcasts: BroadcastService,
    add_members: AddMembersService,
) -> None:
    if not message.from_user or not is_admin(message.from_user.id, admin_ids):
        return
    state = admin_state.get(message.from_user.id)
    if state.step == "WAIT_AUTO_BROADCAST_TEXT":
        if not message.text:
            await message.answer("Kirim payload berupa teks.")
            return
        payload = {"type": "text", "text": message.text, "updated_by": message.from_user.id}
        await broadcasts.set_auto_broadcast_payload(payload)
        admin_state.clear(message.from_user.id)
        enabled = await broadcasts.is_auto_broadcast_enabled()
        await message.answer(
            render_auto_broadcast_payload(payload),
            reply_markup=auto_broadcast_keyboard(True, enabled),
        )
        return
    if state.step == "WAIT_AUTO_BROADCAST_PHOTO":
        if not message.photo:
            await message.answer("Kirim foto dengan caption.")
            return
        payload = {
            "type": "photo",
            "caption": message.caption or "",
            "updated_by": message.from_user.id,
            "file_id": message.photo[-1].file_id,
        }
        if message.bot:
            file = await message.bot.get_file(message.photo[-1].file_id)
            payload["file_url"] = f"https://api.telegram.org/file/bot{message.bot.token}/{file.file_path}"
        await broadcasts.set_auto_broadcast_payload(payload)
        admin_state.clear(message.from_user.id)
        enabled = await broadcasts.is_auto_broadcast_enabled()
        await message.answer(
            render_auto_broadcast_payload(payload),
            reply_markup=auto_broadcast_keyboard(True, enabled),
        )
        return
    if state.step == "WAIT_AUTO_ADD_GROUP":
        group_ref = (message.text or "").strip()
        if not group_ref:
            await message.answer("Kirim link atau username grup.")
            return
        config = await add_members.set_auto_add_config(group_ref, message.from_user.id)
        admin_state.clear(message.from_user.id)
        enabled = await add_members.is_auto_add_enabled()
        await message.answer(
            render_auto_add_config(config),
            reply_markup=auto_add_keyboard(config, enabled),
        )
        return
    if state.step == "WAIT_BROADCAST_MESSAGE":
        payload: dict[str, object]
        if message.photo:
            payload = {"type": "photo", "caption": message.caption or ""}
            if message.bot:
                file = await message.bot.get_file(message.photo[-1].file_id)
                payload["file_url"] = f"https://api.telegram.org/file/bot{message.bot.token}/{file.file_path}"
        elif message.text:
            payload = {"type": "text", "text": message.text}
        else:
            await message.answer("Kirim payload berupa teks atau foto + caption.")
            return
        admin_state.set_step(
            message.from_user.id,
            "WAIT_BROADCAST_TARGET",
            phone=state.data["phone"],
            payload=payload,
        )
        await message.answer(
            "Pilih target broadcast:",
            reply_markup=broadcast_target_keyboard(state.data["phone"]),
        )
        return
    if state.step == "BULK_WAIT_PAYLOAD":
        payload: dict[str, object]
        if message.photo:
            payload = {"type": "photo", "caption": message.caption or ""}
            if message.bot:
                file = await message.bot.get_file(message.photo[-1].file_id)
                payload["file_url"] = f"https://api.telegram.org/file/bot{message.bot.token}/{file.file_path}"
        elif message.text:
            payload = {"type": "text", "text": message.text}
        else:
            await message.answer("Kirim payload berupa teks atau foto + caption.")
            return
        admin_state.set_step(message.from_user.id, "BULK_WAIT_DELAY", payload=payload)
        await message.answer("Pilih delay bulk:", reply_markup=bulk_delay_keyboard())
        return
    if state.step == "BULK_WAIT_RANGE":
        accounts = await runtime_service.list_accounts()
        try:
            phones = parse_account_range(message.text or "", accounts)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        admin_state.set_step(message.from_user.id, "BULK_WAIT_LIMIT", phones=phones, account_range=(message.text or "").strip())
        await message.answer(
            f"Selected accounts: {len(phones)}\nChoose limit per account.",
            reply_markup=bulk_limit_keyboard(),
        )
        return
    if state.step == "WAIT_GROUP":
        group_ref = (message.text or "").strip()
        if not group_ref:
            await message.answer("🔗 Kirim link atau username grup:")
            return
        admin_state.set_step(message.from_user.id, "JOINING", group=group_ref)
        await message.answer("🚪 Akun sedang join ke grup...")
        try:
            phone = state.data["phone"]
            await runtime_service.resolve_group_entity(phone, group_ref)
            await message.answer("✅ Akun berhasil join grup")
            mutual_targets = await runtime_service.get_broadcast_targets(phone, "mutual")
            active7_targets = await runtime_service.get_broadcast_targets(phone, "active7")
            active30_targets = await runtime_service.get_broadcast_targets(phone, "active30")
            mutual_ids = [target["id"] for target in mutual_targets]
            active7_ids = [target["id"] for target in active7_targets]
            active30_ids = [target["id"] for target in active30_targets]
            admin_state.set_step(
                message.from_user.id,
                "READY_ADD",
                phone=phone,
                group=group_ref,
                mutual=mutual_ids,
                active7=active7_ids,
                active30=active30_ids,
            )
            await message.answer(
                f"📊 Analisis kontak selesai\nMutual: {len(mutual_ids)}\nAktif <=30 hari: {len(active30_ids)}\nAktif <=7 hari: {len(active7_ids)}\n\nPilih mode penambahan:",
                reply_markup=add_choice_keyboard(),
            )
        except Exception as exc:
            admin_state.clear(message.from_user.id)
            await message.answer(f"❌ Gagal join atau analisis grup\n{exc}")
        return
    if state.step == "WAIT_SET2FA_OLD_PASSWORD":
        text = (message.text or "").strip()
        phone = state.data.get("phone")
        if not text:
            await message.answer("Kirim password lama dalam bentuk teks, atau ketik BATAL.")
            return
        if text.upper() == "BATAL":
            admin_state.clear(message.from_user.id)
            await message.answer("Set 2FA dibatalkan.")
            return
        if not phone:
            admin_state.clear(message.from_user.id)
            await message.answer("Sesi set 2FA tidak valid. Coba klik tombol 2FA lagi.")
            return
        await message.answer("Mencoba verifikasi password lama...")
        try:
            result = await runtime_service.set_2fa_0707(phone, current_password=text)
            if result["success"]:
                admin_state.clear(message.from_user.id)
                await message.answer(f'2FA untuk {phone} berhasil diatur ke "0707".')
            elif result.get("needs_current_password"):
                await message.answer("Password lama salah. Coba kirim lagi, atau ketik BATAL untuk batal.")
            else:
                admin_state.clear(message.from_user.id)
                await message.answer(f'Gagal mengatur 2FA untuk {phone}: {result["error"]}')
        except Exception as exc:
            await message.answer(f"Terjadi kesalahan saat verifikasi password lama: {exc}")
        return
