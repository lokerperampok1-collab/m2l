const state = require("./state");
const payload = require("./payload");
const targets = require("./targets");
const engine = require("./engine");
const keyboard = require("./keyboard");

/**
 * ===============================
 * MENU BROADCAST (SINGLE)
 * ===============================
 */

/**
 * Handle klik menu 📣 Broadcast
 */
async function handleSebar(ctx) {
  const current = state.getState();

  // Jika sedang running / paused
  if (state.isRunning()) {
    return ctx.reply(
      `📡 Broadcast sedang berjalan\n\nState: ${current.state}`,
      keyboard.getKeyboard(current.state)
    );
  }

  // Reset payload lama (aman)
  payload.clear();
  state.reset();

  state.setState(state.STATES.WAIT_MESSAGE);

  return ctx.reply(
    "📣 Kirim pesan yang ingin di-broadcast\n(Bisa teks atau foto + caption)"
  );
}

/**
 * ===============================
 * HANDLE PESAN BROADCAST
 * ===============================
 * Tanpa #bc
 * Langsung kirim teks / foto
 */
async function handleMessage(ctx) {
  const s = state.getState();
  const msg = ctx.message;

  if (s.state !== state.STATES.WAIT_MESSAGE) return false;
  if (!msg) return false;

  // ===== TEXT =====
  if (msg.text) {
    payload.saveText(msg.text);
    state.setState(state.STATES.WAIT_TARGET);

    await ctx.reply(
      "Pilih target broadcast:",
      keyboard.getKeyboard(state.STATES.WAIT_TARGET)
    );
    return true;
  }

  // ===== PHOTO + CAPTION =====
  if (msg.photo) {
    /**
     * ⚠️ PENTING
     * payload.savePhoto HARUS menerima PATH LOKAL
     * File sudah di-download di bot.js / layer atas
     */
    if (!msg.photoPath) {
      await ctx.reply("❌ Foto tidak valid (path lokal tidak ditemukan).");
      return true;
    }

    payload.savePhoto({
      filePath: msg.photoPath,
      caption: msg.caption || "",
    });

    state.setState(state.STATES.WAIT_TARGET);

    await ctx.reply(
      "Pilih target broadcast:",
      keyboard.getKeyboard(state.STATES.WAIT_TARGET)
    );
    return true;
  }

  return false;
}

/**
 * ===============================
 * HANDLE CALLBACK BUTTON
 * ===============================
 */
async function handleCallback(ctx, data) {
  const s = state.getState();

  switch (data) {
    case "bc:all":
    case "bc:mutual":
    case "bc:active7": {
      if (s.state !== state.STATES.WAIT_TARGET) return;

      let mode = "all";
      if (data === "bc:mutual") mode = "mutual";
      if (data === "bc:active7") mode = "active7";

      state.setState(state.STATES.RUNNING);

      await ctx.reply("🚀 Broadcast dimulai...");

      const result = await engine.run(ctx.client, {
        mode,
      });

      state.reset();
      payload.clear();

      await ctx.reply(
        `✅ Broadcast selesai\n` +
        `Target: ${result.total}\n` +
        `Terkirim: ${result.sent}\n` +
        `Gagal: ${result.failed}`
      );

      return;
    }

    case "bc:cancel": {
      payload.clear();
      state.reset();
      await ctx.reply("❌ Broadcast dibatalkan.");
      return;
    }

    default:
      return;
  }
}

module.exports = {
  handleSebar,
  handleMessage,
  handleCallback,
};
