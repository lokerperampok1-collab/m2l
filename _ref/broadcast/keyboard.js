// broadcast/keyboard.js

/**
 * Helper membuat satu tombol
 */
function btn(text, data) {
  return { text, callback_data: data };
}

/**
 * Helper membuat keyboard
 */
function keyboard(rows) {
  return {
    reply_markup: {
      inline_keyboard: rows,
    },
  };
}

/**
 * Keyboard berdasarkan state broadcast
 */
function getKeyboard(state) {
  switch (state) {
    case "IDLE":
      return keyboard([
        [btn("➕ Buat Broadcast", "bc:create")],
      ]);

    case "DRAFT":
      return keyboard([
        [btn("✏️ UBAH TEKS", "bc:edit")],
        [
          btn("✅ YAKIN, 100%", "bc:confirm"),
          btn("❌ HAPUS", "bc:delete"),
        ],
      ]);

    case "READY":
      return keyboard([
        [btn("🚀 MULAI KIRIM", "bc:start")],
        [btn("❌ BATAL", "bc:cancel")],
      ]);

    case "RUNNING":
      return keyboard([
        [
          btn("⏸ PAUSE", "bc:pause"),
          btn("⏹ STOP", "bc:stop"),
        ],
      ]);

    case "PAUSED":
      return keyboard([
        [
          btn("▶️ LANJUTKAN", "bc:resume"),
          btn("⏹ STOP", "bc:stop"),
        ],
      ]);

    case "DONE":
      return keyboard([
        [btn("🔁 BROADCAST BARU", "bc:reset")],
      ]);

    case "STOPPED":
      return keyboard([
        [btn("🔁 BROADCAST BARU", "bc:reset")],
      ]);

    default:
      // fallback aman
      return keyboard([
        [btn("🔁 RESET", "bc:reset")],
      ]);
  }
}

module.exports = {
  getKeyboard,
};