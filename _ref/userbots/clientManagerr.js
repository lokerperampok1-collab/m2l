// userbots/clientManager.js

const { TelegramClient, Api } = require("telegram");
const { StringSession } = require("telegram/sessions");
const fs = require("fs");
const path = require("path");
const { apiId, apiHash, addDelay } = require("../config");

const clients = {};

// Tambahkan di bagian bawah module.exports clientManager.js
// Di userbots/clientManager.js
async function disconnectClient(name) {
  if (clients[name]) {
    const client = clients[name];
    try {
      // 1. Paksa stop update loop (Ini kunci anti-timeout)
      if (client._updateLoop) {
        client._updateLoop = false;
      }
      
      // 2. Hapus semua listener agar tidak ada memory leak
      client.removeAllListeners();

      // 3. Putus koneksi & hancurkan instance
      await client.disconnect();
      await client.destroy(); 
      
      delete clients[name];
      console.log(`[OFFLINE] ${name} diputuskan secara bersih.`);
      return true;
    } catch (e) {
      delete clients[name];
      return false;
    }
  }
}
/* ================== UTILS ================== */
function sleep(ms) {
  return new Promise(r => setTimeout(r, ms));
}

// username/public link normalization
function normalizeGroupInput(input) {
  input = (input || "").trim();

  input = input.replace("https://t.me/", "");
  input = input.replace("http://t.me/", "");
  input = input.replace("t.me/", "");
  input = input.replace("@", "");
  input = input.replace("/", "");

  return input.trim();
}

// extract invite hash from private links
function extractInviteHash(input) {
  input = (input || "").trim();

  // https://t.me/+AbCdEf123
  let m = input.match(/t\.me\/\+([a-zA-Z0-9_-]+)/);
  if (m) return m[1];

  // https://t.me/joinchat/AbCdEf123
  m = input.match(/t\.me\/joinchat\/([a-zA-Z0-9_-]+)/);
  if (m) return m[1];

  return null;
}

/**
 * ✅ PATCH: parse FloodWait seconds dari:
 * - object error GramJS (e.seconds / e.errorMessage / e.message)
 * - string "FLOOD_WAIT_123"
 * - string "A wait of 123 seconds is required"
 */
function parseWaitSeconds(errOrMsg) {
  const raw = errOrMsg;

  // 1) object error GramJS (paling akurat)
  try {
    if (raw && typeof raw === "object") {
      // GramJS biasanya punya e.seconds (number)
      if (typeof raw.seconds === "number") return raw.seconds;

      // Kadang seconds dibungkus Integer { value: ...n }
      if (raw.seconds && typeof raw.seconds === "object" && raw.seconds.value != null) {
        return Number(raw.seconds.value);
      }

      // Ambil dari errorMessage / message bila ada
      if (raw.errorMessage) {
        const s = parseWaitSeconds(String(raw.errorMessage));
        if (s != null) return s;
      }
      if (raw.message) {
        const s2 = parseWaitSeconds(String(raw.message));
        if (s2 != null) return s2;
      }
    }
  } catch {}

  // 2) string parsing
  const msg = String(raw || "");

  let m = msg.match(/FLOOD_WAIT_?(\d+)/i);
  if (m) return parseInt(m[1], 10);

  m = msg.match(/A wait of (\d+) seconds is required/i);
  if (m) return parseInt(m[1], 10);

  return null;
}

/* ================== CLIENT LOADER ================== */
async function loadClient(name) {
  if (clients[name]) {
    const c = clients[name];
    if (!c.connected) await c.connect();
    return c;
  }

  const sessionPath = path.join(__dirname, `../perampok/${name}.session`);
  if (!fs.existsSync(sessionPath))
    throw new Error(`Session ${name} tidak ditemukan`);

  const sessionStr = fs.readFileSync(sessionPath, "utf8").trim();
  const session = new StringSession(sessionStr);

  const client = new TelegramClient(session, apiId, apiHash, {
    connectionRetries: 5
  });

  await client.connect();

  // ✅ pastikan authorized (kadang session corrupt)
  const ok = await client.checkAuthorization();
  if (!ok) {
    await client.disconnect();
    throw new Error(`Session ${name} tidak authorized / belum login`);
  }

  clients[name] = client;
  return client;
}

/* ================== RESOLVE GROUP ENTITY ================== */
async function resolveGroupEntity(client, groupLink) {
  groupLink = (groupLink || "").trim();
  const inviteHash = extractInviteHash(groupLink);

  // ✅ private invite
  if (inviteHash) {
    const check = await client.invoke(
      new Api.messages.CheckChatInvite({ hash: inviteHash })
    );

    // ChatInviteAlready punya chat
    if (check.chat) return check.chat;

    // fallback: join dulu via ImportChatInvite lalu resolve ulang
    await client.invoke(new Api.messages.ImportChatInvite({ hash: inviteHash }));

    const check2 = await client.invoke(
      new Api.messages.CheckChatInvite({ hash: inviteHash })
    );
    if (check2.chat) return check2.chat;

    throw new Error("Tidak bisa resolve entity grup dari invite link");
  }

  // ✅ username/public link
  const normalized = normalizeGroupInput(groupLink);
  return await client.getEntity(normalized);
}

/* ================== JOIN GROUP (FULL SUPPORT) ================== */
async function joinGroup(name, groupLink) {
  const client = await loadClient(name);

  groupLink = (groupLink || "").trim();
  const inviteHash = extractInviteHash(groupLink);

  try {
    // ✅ PRIVATE INVITE LINK
    if (inviteHash) {
      await client.invoke(
        new Api.messages.ImportChatInvite({
          hash: inviteHash
        })
      );
      return true;
    }

    // ✅ USERNAME / PUBLIC LINK
    const normalized = normalizeGroupInput(groupLink);
    const entity = await client.getEntity(normalized);

    await client.invoke(
      new Api.channels.JoinChannel({
        channel: entity
      })
    );

    return true;

  } catch (e) {
    const msg = String(e.errorMessage || e.message || e);

    // ✅ kalau sudah join → anggap sukses
    if (
      msg.includes("USER_ALREADY_PARTICIPANT") ||
      msg.includes("already a participant")
    ) {
      return true;
    }

    // ✅ FloodWait: tunggu sesuai seconds dari Telegram (kalau ada)
    const wait = parseWaitSeconds(e) || parseWaitSeconds(msg);
    if (wait) {
      console.log("[JOIN] FLOODWAIT:", `A wait of ${wait} seconds is required`);
      await sleep((wait + 5) * 1000);
      return false;
    }

    console.log("[JOIN GROUP ERROR]", msg);
    throw e;
  }
}

/* ================== ADD CONTACTS SAFE + PROGRESS ================== */
async function addContactsSafe(name, users, groupLink, onProgress) {
  const client = await loadClient(name);

  // (opsional) checkpoint cooldown
  const CHECKPOINT_EVERY = 101;
  const CHECKPOINT_SLEEP_MS = 60 * 1000;

  // ✅ resolve entity group sekali saja
  const groupEntity = await resolveGroupEntity(client, groupLink);

  // ✅ join group sekali (kalau channel)
  try {
    if (groupEntity.className === "Channel") {
      await client.invoke(new Api.channels.JoinChannel({ channel: groupEntity }));
    }
  } catch (e) {
    const msg = String(e.errorMessage || e.message || e);
    if (!msg.includes("USER_ALREADY_PARTICIPANT")) {
      console.log("[JOIN BEFORE ADD ERROR]", msg);
    }
  }

  const result = {
    total: users.length,
    success: 0,
    skipped: 0,
    failed: 0,
  };

  let processedCount = 0;

  async function checkpoint(i) {
    if (processedCount % CHECKPOINT_EVERY !== 0) return;

    await onProgress?.({
      ...result,
      current: i + 1,
      note: `⚠️ Sudah memproses ${processedCount} user. Cooldown sebentar agar aman...`
    });

    await sleep(CHECKPOINT_SLEEP_MS);
    try { await client.disconnect(); } catch {}
    try { await client.connect(); } catch {}
  }

  for (let i = 0; i < users.length; i++) {
    const u = users[i];
    const uid = u.id;

    await onProgress?.({
      ...result,
      current: i + 1,
      note: `Processing ${uid}`
    });

    let inputUser;
    try {
      inputUser = await client.getInputEntity(uid);
    } catch (e) {
      result.failed++;
      processedCount++;

      await onProgress?.({
        ...result,
        current: i + 1,
        note: `❌ Cannot resolve user ${uid}`
      });

      await checkpoint(i);
      continue;
    }

    try {
      if (groupEntity.className === "Channel") {
        await client.invoke(
          new Api.channels.InviteToChannel({
            channel: groupEntity,
            users: [inputUser],
          })
        );
      }
      else if (groupEntity.className === "Chat") {
        await client.invoke(
          new Api.messages.AddChatUser({
            chatId: groupEntity.id,
            userId: inputUser,
            fwdLimit: 0,
          })
        );
      } else {
        result.failed++;
        processedCount++;

        await onProgress?.({
          ...result,
          current: i + 1,
          note: `❌ Unknown group type: ${groupEntity.className}`
        });

        await checkpoint(i);
        continue;
      }

      result.success++;
      await onProgress?.({
        ...result,
        current: i + 1,
        note: `✅ Added ${uid}`
      });

      await sleep(addDelay + Math.floor(Math.random() * 300));

    } catch (e) {
      const msg = String(e.errorMessage || e.message || e);

      /* ================== ✅ PATCH FLOODWAIT ==================
         - baca seconds dari object error GramJS / string
         - log "A wait of X seconds is required" (Telegram banget)
         - lanjut ke user berikutnya setelah wait selesai
      ========================================================== */
      const wait = parseWaitSeconds(e) || parseWaitSeconds(msg);
      if (wait) {
        result.skipped++;
        processedCount++;

        await onProgress?.({
          ...result,
          current: i + 1,
          note: `⚠️ FloodWait ${wait}s... menunggu sampai selesai lalu lanjut otomatis.`
        });

        console.log("[FLOODWAIT]", `A wait of ${wait} seconds is required`);
        await sleep((wait + 5) * 1000);

        // reconnect ringan
        try { await client.disconnect(); } catch {}
        try { await client.connect(); } catch {}

        continue;
      }

      if (msg.includes("PEER_FLOOD")) {
        result.failed++;
        processedCount++;

        await onProgress?.({
          ...result,
          current: i + 1,
          note: `⛔ PEER_FLOOD detected, STOP`
        });
        break;
      }

      // ✅ skip common errors (+ USER_IS_BLOCKED)
      if (
        msg.includes("USER_PRIVACY_RESTRICTED") ||
        msg.includes("USER_ALREADY_PARTICIPANT") ||
        msg.includes("USER_NOT_MUTUAL_CONTACT") ||
        msg.includes("USER_IS_BLOCKED")
      ) {
        result.skipped++;
        processedCount++;

        await onProgress?.({
          ...result,
          current: i + 1,
          note: `⚠️ Skip ${uid} (${msg})`
        });

        await sleep(800);

        await checkpoint(i);
        continue;
      }

      if (
        msg.includes("CHAT_ADMIN_REQUIRED") ||
        msg.includes("CHAT_WRITE_FORBIDDEN")
      ) {
        result.failed++;
        processedCount++;

        await onProgress?.({
          ...result,
          current: i + 1,
          note: `⛔ Tidak punya izin invite (admin required) STOP`
        });
        break;
      }

      result.failed++;
      processedCount++;

      console.log("[ADD ERROR]", uid, msg);
      await onProgress?.({
        ...result,
        current: i + 1,
        note: `❌ Fail ${uid}`
      });

      await sleep(1200);

      await checkpoint(i);
      continue;
    }

    processedCount++;
    await checkpoint(i);
  }

  return result;
}

module.exports = {
  loadClient,
  joinGroup,
  addContactsSafe,
  disconnectClient
};
