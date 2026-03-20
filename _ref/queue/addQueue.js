// queue/addQueue.js

const { addContactsSafe } = require("../userbots/clientManager");
const { acquireAccountLock, releaseAccountLock, getLockInfo } = require("./accountLock");

async function safeEdit(ctx, chatId, msgId, text) {
  try {
    await ctx.telegram.editMessageText(chatId, msgId, null, text);
  } catch (e) {
    // ignore edit fail
  }
}

function startAddJob({ chatId, ctx, account, users, group }) {
  // ✅ Lock per account (pakai API baru)
  const ok = acquireAccountLock(account, { type: "add", group, chatId });

  if (!ok) {
    const info = getLockInfo(account);

    ctx.telegram.sendMessage(
      chatId,
      `⏳ Akun ${account} sedang menjalankan tugas lain.\n` +
        (info
          ? `📌 Task: ${info.type || "-"}\n🎯 Group: ${info.group || "-"}\n`
          : "")
    );
    return;
  }

  (async () => {
    const progressMsg = await ctx.telegram.sendMessage(
      chatId,
      `🚀 Proses dimulai\n` +
        `👤 Akun: ${account}\n` +
        `🎯 Grup: ${group}\n` +
        `Total: ${users.length} kontak\n\n` +
        `Menyiapkan...`
    );

    const progressMsgId = progressMsg.message_id;
    let lastEdit = 0;

    async function updateProgress(text, force = false) {
      const now = Date.now();
      // ✅ throttling aman
      if (!force && now - lastEdit < 1200) return;
      lastEdit = now;
      await safeEdit(ctx, chatId, progressMsgId, text);
    }

    try {
      const result = await addContactsSafe(account, users, group, async (p) => {
        const text =
          `📌 Add Mutual Progress\n` +
          `👤 Akun: ${account}\n` +
          `🎯 Grup: ${group}\n\n` +
          `Total: ${p.total}\n` +
          `✅ Success: ${p.success}\n` +
          `⚠️ Skipped: ${p.skipped}\n` +
          `❌ Failed: ${p.failed}\n` +
          `➡️ Current: ${p.current}/${p.total}\n` +
          (p.note ? `📝 ${p.note}\n` : "");

        await updateProgress(text);
      });

      // ✅ force final update
      await updateProgress(
        `✅ Selesai!\n` +
          `👤 Akun: ${account}\n` +
          `🎯 Grup: ${group}\n\n` +
          `Total: ${result.total}\n` +
          `✅ Success: ${result.success}\n` +
          `⚠️ Skipped: ${result.skipped}\n` +
          `❌ Failed: ${result.failed}`,
        true
      );

    } catch (e) {
      console.log("ADD JOB ERROR:", e.message);

      await ctx.telegram.sendMessage(chatId, "❌ Job gagal: " + e.message);
      // ✅ force edit final state walau error
      await updateProgress("❌ Job gagal: " + e.message, true);

    } finally {
      // ✅ Cleanup memory: unlock selalu
      releaseAccountLock(account);
    }
  })();
}

module.exports = { startAddJob };

