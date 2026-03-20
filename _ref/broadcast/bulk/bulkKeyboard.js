// broadcast/bulk/bulkKeyboard.js

const { Markup } = require("telegraf");

/**
 * Keyboard awal Bulk Broadcast
 */
function startKeyboard() {
  return Markup.inlineKeyboard([
    [Markup.button.callback("📦 Buat Payload Bulk", "bulk:create")],
    [Markup.button.callback("❌ Batal", "bulk:cancel")],
  ]);
}

/**
 * Keyboard pilih delay (0–5 detik)
 */
function delayKeyboard() {
  return Markup.inlineKeyboard([
    [
      Markup.button.callback("0s", "bulk:delay:0"),
      Markup.button.callback("1s", "bulk:delay:1"),
      Markup.button.callback("2s", "bulk:delay:2"),
    ],
    [
      Markup.button.callback("3s", "bulk:delay:3"),
      Markup.button.callback("4s", "bulk:delay:4"),
      Markup.button.callback("5s", "bulk:delay:5"),
    ],
    [Markup.button.callback("❌ Batal", "bulk:cancel")],
  ]);
}

/**
 * Keyboard limit kontak per akun
 */
function limitKeyboard() {
  return Markup.inlineKeyboard([
    [
      Markup.button.callback("20 / Nomor", "bulk:limit:20"),
      Markup.button.callback("All / Nomor", "bulk:limit:all"),
    ],
    [Markup.button.callback("❌ Batal", "bulk:cancel")],
  ]);
}

/**
 * Keyboard konfirmasi akhir
 */
function confirmKeyboard() {
  return Markup.inlineKeyboard([
    [
      Markup.button.callback("✅ Mulai Bulk", "bulk:start"),
      Markup.button.callback("❌ Batal", "bulk:cancel"),
    ],
  ]);
}

/**
 * Keyboard saat RUNNING
 */
function runningKeyboard() {
  return Markup.inlineKeyboard([
    [
      Markup.button.callback("⏸ Pause", "bulk:pause"),
      Markup.button.callback("⏹ Stop", "bulk:stop"),
    ],
  ]);
}

/**
 * Keyboard saat PAUSED
 */
function pausedKeyboard() {
  return Markup.inlineKeyboard([
    [
      Markup.button.callback("▶️ Resume", "bulk:resume"),
      Markup.button.callback("⏹ Stop", "bulk:stop"),
    ],
  ]);
}

module.exports = {
  startKeyboard,
  delayKeyboard,
  limitKeyboard,
  confirmKeyboard,
  runningKeyboard,
  pausedKeyboard,
};
