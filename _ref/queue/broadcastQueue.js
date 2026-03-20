// queue/broadcastQueue.js (START FROM SCRATCH - STABLE)
// ✅ Lock per akun
// ✅ Broadcast mutual / active7
// ✅ Support text/photo/doc
// ✅ FloodWait wait penuh (tidak skip user yang sama)
// ✅ Progress throttling + final force edit
// ✅ Cleanup memory

const axios = require("axios");
const { Api } = require("telegram");
const { acquireAccountLock, releaseAccountLock } = require("./accountLock");
const { loadClient } = require("../userbots/clientManager");

const runningJobs = {}; // key = account

function sleep(ms) {
  return new Promise(r => setTimeout(r, ms));
}

function parseFloodWaitSeconds(msg) {
  const m = String(msg || "").match(/(\d+)\s*seconds/i);
  if (!m) return null;
  return parseInt(m[1], 10);
}

async function resolvePeer(client, userId) {
  try {
    return await client.getInputEntity(userId);
  } catch {
    try {
      const ent = await client.getEntity(userId);
      return await client.getInputEntity(ent);
    } catch {
      return null;
    }
  }
}

async function getTargets(client, mode) {
  const res = await client.invoke(new Api.contacts.GetContacts({ hash: 0 }));
  let targets = res.users || [];
  const now = Math.floor(Date.now() / 1000);

  if (mode === "mutual") {
    targets = targets.filter(u => u.mutualContact);
  }

  if (mode === "active7") {
    targets = targets.filter(
      u =>
        u.mutualContact &&
        u.status?.wasOnline &&
        now - u.status.wasOnline <= 7 * 86400
    );
  }

  return targets;
}

async function sendPayload(client, ctx, peer, payload) {
  // TEXT
  if (payload.type === "text") {
    return client.sendMessage(peer, { message: payload.text });
  }

  // PHOTO
  if (payload.type === "photo") {
    const fileLink = await ctx.telegram.getFileLink(payload.file_id);
    const res = await axios.get(fileLink.href, { responseType: "arraybuffer" });

    return client.sendFile(peer, {
      file: {
        buffer: Buffer.from(res.data),
        name: "photo.jpg"
      },
      mimeType: "image/jpeg",
      caption: payload.caption || ""
    });
  }

  // DOCUMENT
  if (payload.type === "document") {
    const fileLink = await ctx.telegram.getFileLink(payload.file_id);
    const res = await axios.get(fileLink.href, { responseType: "arraybuffer" });

    return client.sendFile(peer, {
      file: {
        buffer: Buffer.from(res.data),
        name: payload.file_name || "file"
      },
      mimeType: payload.mime_type || "application/octet-stream",
      caption: payload.caption || ""
    });
  }

  throw new Error("Unsupported payload");
}

/**
 * payload structure:
 * {
 *   type: "text" | "photo" | "document",
 *   text?, file_id?, caption?, file_name?, mime_type?
 * }
 */

function startBroadcastJob({ chatId, ctx, account, mode, payload }) {
  if (runningJobs[account]) {
    ctx.telegram.sendMessage(chatId, `⏳ Akun ${account} sedang menjalankan job lain.`);
    return;
  }

  runningJobs[account] = true;

  (async () => {
    const lockOk = acquireAccountLock(account);
    if (!lockOk) {
      await ctx.telegram.sendMessage(chatId, `⏳ Akun ${account} masih terkunci (job lain sedang jalan).`);
      delete runningJobs[account];
      return;
    }

    const progressMsg = await ctx.telegram.sendMessage(
      chatId,
      `📣 Broadcast dimulai\n👤 Akun: ${account}\nMode: ${mode}\n\nMenyiapkan target...`
    );
    const msgId = progressMsg.message_id;

    let sent = 0;
    let failed = 0;
    let skipped = 0;
    let lastEdit = 0;

    async function safeEdit(text, force = false) {
      const now = Date.now();
      if (!force && now - lastEdit < 1200) return;
      lastEdit = now;

      try {
        await ctx.telegram.editMessageText(chatId, msgId, null, text);
      } catch {}
    }

    try {
      const client = await loadClient(account);
      const targets = await getTargets(client, mode);

      if (!targets.length) {
        await safeEdit("❌ Target kosong / tidak ada kontak sesuai mode.", true);
        return;
      }

      await safeEdit(
        `📣 Broadcast\n👤 Akun: ${account}\nMode: ${mode}\n\nTarget: ${targets.length}\n🚀 Mulai mengirim...`
      );

      for (let i = 0; i < targets.length; i++) {
        const u = targets[i];

        const peer = await resolvePeer(client, u.id);
        if (!peer) {
          skipped++;
          continue;
        }

        try {
          await sendPayload(client, ctx, peer, payload);
          sent++;
        } catch (e) {
          const msg = String(e.message || "");

          // ✅ FloodWait → tunggu penuh lalu retry user yang sama
          if (msg.includes("FLOOD_WAIT") || msg.includes("A wait of")) {
            const wait = parseFloodWaitSeconds(msg) || 60;

            await safeEdit(
              `📣 Broadcast Progress\n👤 Akun: ${account}\nMode: ${mode}\n\n` +
                `Target: ${targets.length}\n` +
                `✅ Sent: ${sent}\n` +
                `❌ Failed: ${failed}\n` +
                `⚠️ Skipped: ${skipped}\n` +
                `➡️ Current: ${i + 1}/${targets.length}\n\n` +
                `⏳ FloodWait ${wait}s... menunggu penuh lalu lanjut...`,
              true
            );

            await sleep((wait + 3) * 1000);
            i--; // ✅ retry user yang sama
            continue;
          }

          if (msg.includes("PEER_FLOOD")) {
            await safeEdit("⛔ PEER_FLOOD detected. Broadcast dihentikan.", true);
            return;
          }

          failed++;
        }

        await safeEdit(
          `📣 Broadcast Progress\n` +
            `👤 Akun: ${account}\nMode: ${mode}\n\n` +
            `Target: ${targets.length}\n` +
            `✅ Sent: ${sent}\n` +
            `❌ Failed: ${failed}\n` +
            `⚠️ Skipped: ${skipped}\n` +
            `➡️ Current: ${i + 1}/${targets.length}`
        );

        await sleep(1000);
      }

      await safeEdit(
        `✅ Broadcast selesai!\n` +
          `👤 Akun: ${account}\nMode: ${mode}\n\n` +
          `Target: ${targets.length}\n` +
          `✅ Sent: ${sent}\n` +
          `❌ Failed: ${failed}\n` +
          `⚠️ Skipped: ${skipped}`,
        true
      );

    } catch (e) {
      await ctx.telegram.sendMessage(chatId, `❌ Broadcast gagal: ${e.message}`);
    } finally {
      releaseAccountLock(account);
      delete runningJobs[account];
    }
  })();
}

module.exports = { startBroadcastJob };

