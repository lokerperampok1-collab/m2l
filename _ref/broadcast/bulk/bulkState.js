// broadcast/bulk/bulkState.js

const STATES = {
  IDLE: "IDLE",
  WAIT_PAYLOAD: "WAIT_PAYLOAD",
  WAIT_DELAY: "WAIT_DELAY",
  WAIT_ACCOUNT_RANGE: "WAIT_ACCOUNT_RANGE",
  WAIT_LIMIT: "WAIT_LIMIT",
  CONFIRM: "CONFIRM",
  RUNNING: "RUNNING",
  PAUSED: "PAUSED",
  DONE: "DONE",
  STOPPED: "STOPPED",
};

// state bulk GLOBAL (1 proses bulk dalam satu waktu)
let state = {
  state: STATES.IDLE,

  // config dari user
  delayMs: null,            // delay per pesan (ms)
  accountRange: null,       // { start, end } atau "all"
  limitPerAccount: null,    // number | "ALL"

  // runtime
  currentAccountIndex: 0,
  totalAccounts: 0,

  // statistik
  stats: {
    sent: 0,
    failed: 0,
  },
};

/**
 * Set state bulk
 */
function setState(newState, extra = {}) {
  state = {
    ...state,
    state: newState,
    ...extra,
  };
}

/**
 * Ambil seluruh state
 */
function getState() {
  return state;
}

/**
 * Reset ke kondisi awal
 */
function reset() {
  state = {
    state: STATES.IDLE,
    delayMs: null,
    accountRange: null,
    limitPerAccount: null,
    currentAccountIndex: 0,
    totalAccounts: 0,
    stats: { sent: 0, failed: 0 },
  };
}

/**
 * Helper status
 */
function isRunning() {
  return state.state === STATES.RUNNING;
}

function isPaused() {
  return state.state === STATES.PAUSED;
}

function isStopped() {
  return state.state === STATES.STOPPED;
}

module.exports = {
  STATES,
  setState,
  getState,
  reset,
  isRunning,
  isPaused,
  isStopped,
};
