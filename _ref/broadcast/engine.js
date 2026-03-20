// broadcast/engine.js

const fs = require("fs");
const state = require("./state");
const payloadStore = require("./payload");
const targetsStore = require("./targets");

const DEFAULT_DELAY_MS = 500;

function sleep(ms) {
  return new Promise(r => setTimeout(r, ms));
}

/**
 * Kirim 1 pesan ke 1 target
 */
async function sendOne(client, target, payload) {
  if (payload.type === "text") {
    await client.sendMessage(target.id, {
      message: payload.text,
    });
    return;
  }

  if (payload.type === "photo") {
    await client.sendFile(target.id, {
      file: payload.filePath,
      caption: payload.caption || "",
    });
    return;
  }

  throw new Error("Unsupported payload type");
}

/**
 * ENGINE UTAMA
 * - client: GramJS client
 * - options (opsional):
 *   {
 *     overridePayload,
 *     overrideTargets,
 *     delayMs
 *   }
 */
async function run(client, options = {}) {
  // ================= AMBIL PAYLOAD =================
  const payload =
    options.overridePayload ||
    payloadStore.get();

  if (!payload) {
    throw new Error("Payload kosong");
  }

  // ================= AMBIL TARGET =================
  const targets =
    options.overrideTargets ||
    targetsStore.load();

  if (!Array.isArray(targets) || !targets.length) {
    return;
  }

  const delayMs =
    typeof options.delayMs === "number"
      ? options.delayMs
      : DEFAULT_DELAY_MS;

  let sent = 0;
  let failed = 0;

  for (let i = 0; i < targets.length; i++) {
    // ===== HANDLE PAUSE / STOP (SINGLE MODE) =====
    const cur = state.getState();
    if (cur.state === state.STATES.PAUSED) {
      while (state.getState().state === state.STATES.PAUSED) {
        await sleep(1000);
      }
    }

    if (cur.state === state.STATES.STOPPED) break;

    try {
      await sendOne(client, targets[i], payload);
      sent++;
    } catch (e) {
      failed++;
      console.error(
        "Failed send to",
        targets[i]?.id,
        e?.message || e
      );
    }

    await sleep(delayMs);
  }

  // ================= CLEANUP FOTO (HANYA SINGLE MODE) =================
  if (
    !options.overridePayload &&
    payload.type === "photo" &&
    payload.filePath &&
    fs.existsSync(payload.filePath)
  ) {
    fs.unlinkSync(payload.filePath);
  }

  // ================= UPDATE STATE SINGLE =================
  if (!options.overridePayload) {
    state.setState(state.STATES.DONE, {
      stats: { sent, failed },
    });
    payloadStore.clear();
  }

  return { sent, failed };
}

module.exports = {
  run,
};
