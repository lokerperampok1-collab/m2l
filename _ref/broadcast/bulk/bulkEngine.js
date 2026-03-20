// broadcast/bulk/bulkEngine.js

const bulkState = require("./bulkState");
const bulkPayload = require("./bulkPayload");
const bulkSession = require("./bulkSession");
const engine = require("../engine");
const { disconnectClient } = require("../../userbots/clientManager");

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

let stopped = false;
let paused = false;
let running = false;

async function start() {
  if (running) {
    throw new Error("Bulk sedang berjalan");
  }

  running = true;
  stopped = false;
  paused = false;

  const current = bulkState.getState();
  const payload = bulkPayload.get();
  const sessions = bulkSession.getSelectedAccounts();

  if (!payload) {
    running = false;
    throw new Error("Payload bulk belum dibuat");
  }

  if (!sessions.length) {
    running = false;
    throw new Error("Belum ada akun yang dipilih");
  }

  const delayMs =
    typeof current.delayMs === "number" && current.delayMs >= 0
      ? current.delayMs
      : 1000;

  bulkState.setState(bulkState.STATES.RUNNING, {
    totalAccounts: sessions.length,
    currentAccountIndex: 0,
    stats: { sent: 0, failed: 0 },
  });

  try {
    for (let i = 0; i < sessions.length; i++) {
      if (stopped) break;

      while (paused && !stopped) {
        await sleep(1000);
      }
      if (stopped) break;

      const phone = sessions[i];
      let client;

      client = await bulkSession.loadClient(phone);
      try {
        const targets = await bulkSession.getTargetsForClient(client);
        const result = await engine.run(client, {
          overridePayload: payload,
          overrideTargets: targets,
          delayMs,
        });

        const curState = bulkState.getState();
        bulkState.setState(bulkState.STATES.RUNNING, {
          currentAccountIndex: i + 1,
          stats: {
            sent: curState.stats.sent + (result?.sent || 0),
            failed: curState.stats.failed + (result?.failed || 0),
          },
        });
      } catch (e) {
        console.error("Bulk error on account", phone, e.message);
      } finally {
        await disconnectClient(phone).catch(() => {});
      }
    }
  } finally {
    if (stopped) {
      bulkState.setState(bulkState.STATES.STOPPED);
    } else {
      bulkState.setState(bulkState.STATES.DONE);
    }
    running = false;
  }
}

function pause() {
  if (!running) return;
  paused = true;
  const current = bulkState.getState();
  if (current.state === bulkState.STATES.RUNNING) {
    bulkState.setState(bulkState.STATES.PAUSED);
  }
}

function resume() {
  if (!running) return;
  paused = false;
  const current = bulkState.getState();
  if (current.state === bulkState.STATES.PAUSED) {
    bulkState.setState(bulkState.STATES.RUNNING);
  }
}

function stop() {
  if (!running) return;
  stopped = true;
  paused = false;
  const current = bulkState.getState();
  if (
    current.state === bulkState.STATES.RUNNING ||
    current.state === bulkState.STATES.PAUSED
  ) {
    bulkState.setState(bulkState.STATES.STOPPED);
  }
}

function isRunning() {
  return running;
}

module.exports = {
  start,
  pause,
  resume,
  stop,
  isRunning,
};
