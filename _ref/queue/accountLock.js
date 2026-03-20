// queue/accountLock.js

const locks = {};
// contoh:
// locks["+62812xxx"] = { running: true, startedAt: 1700000000000, meta: {...} }

function acquireAccountLock(account, meta = {}) {
  if (!account) return false;

  // kalau sudah lock, berarti masih jalan
  if (locks[account]?.running) return false;

  locks[account] = {
    running: true,
    startedAt: Date.now(),
    meta // ✅ simpan metadata task (type, group, chatId, dst)
  };

  return true;
}

function releaseAccountLock(account) {
  if (!account) return;
  delete locks[account];
}

/**
 * optional cleanup untuk lock yang stuck (misal job crash)
 * default: lock lebih dari 24 jam dianggap mati dan dibuang
 */
function cleanupLocks(maxAgeMs = 24 * 60 * 60 * 1000) {
  const now = Date.now();
  for (const acc in locks) {
    const lock = locks[acc];
    if (!lock?.startedAt) {
      delete locks[acc];
      continue;
    }

    if (now - lock.startedAt > maxAgeMs) {
      delete locks[acc];
    }
  }
}

function isLocked(account) {
  return !!locks[account]?.running;
}

function getLockInfo(account) {
  return locks[account]?.meta || null;
}

function getAllLocks() {
  return locks;
}

module.exports = {
  acquireAccountLock,
  releaseAccountLock,
  cleanupLocks,
  isLocked,
  getLockInfo,
  getAllLocks
};

