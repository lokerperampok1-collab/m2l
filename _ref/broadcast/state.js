// broadcast/state.js
const fs = require("fs");
const path = require("path");

const STATE_FILE = path.join(__dirname, "state.json");

// State yang diizinkan
const STATES = {
  IDLE: "IDLE",
  DRAFT: "DRAFT",
  READY: "READY",
  RUNNING: "RUNNING",
  PAUSED: "PAUSED",
  STOPPED: "STOPPED",
  DONE: "DONE",
};

// Default state awal
const DEFAULT_STATE = {
  state: STATES.IDLE,
  account: null,          // nomor / account aktif
  index: 0,               // index target saat RUNNING
  stats: {
    sent: 0,
    failed: 0,
  },
  updatedAt: Date.now(),
};

// ====== Internal Helper ======

function ensureFile() {
  if (!fs.existsSync(STATE_FILE)) {
    fs.writeFileSync(
      STATE_FILE,
      JSON.stringify(DEFAULT_STATE, null, 2)
    );
  }
}

function readState() {
  ensureFile();
  try {
    const raw = fs.readFileSync(STATE_FILE, "utf-8");
    return JSON.parse(raw);
  } catch (err) {
    // Jika file corrupt → reset aman
    fs.writeFileSync(
      STATE_FILE,
      JSON.stringify(DEFAULT_STATE, null, 2)
    );
    return { ...DEFAULT_STATE };
  }
}

function writeState(data) {
  data.updatedAt = Date.now();
  fs.writeFileSync(STATE_FILE, JSON.stringify(data, null, 2));
}

// ====== Public API ======

/**
 * Ambil state saat ini
 */
function getState() {
  return readState();
}

/**
 * Set state baru (validasi ketat)
 */
function setState(newState, extra = {}) {
  if (!Object.values(STATES).includes(newState)) {
    throw new Error(`Invalid broadcast state: ${newState}`);
  }

  const current = readState();

  const next = {
    ...current,
    ...extra,
    state: newState,
    updatedAt: Date.now(),
  };

  writeState(next);
  return next;
}

/**
 * Update index target (saat RUNNING)
 */
function updateIndex(index) {
  const current = readState();
  writeState({
    ...current,
    index,
  });
}

/**
 * Update statistik kirim
 */
function updateStats({ sent = 0, failed = 0 }) {
  const current = readState();
  writeState({
    ...current,
    stats: {
      sent: current.stats.sent + sent,
      failed: current.stats.failed + failed,
    },
  });
}

/**
 * Reset total (kembali ke IDLE)
 */
function reset() {
  writeState({ ...DEFAULT_STATE });
  return { ...DEFAULT_STATE };
}

/**
 * Helper: cek apakah sedang broadcast aktif
 */
function isRunning() {
  const { state } = readState();
  return state === STATES.RUNNING || state === STATES.PAUSED;
}

module.exports = {
  STATES,
  getState,
  setState,
  updateIndex,
  updateStats,
  reset,
  isRunning,
};