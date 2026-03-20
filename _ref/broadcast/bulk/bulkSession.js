// broadcast/bulk/bulkSession.js

const { Api } = require("telegram");
const { loadClient } = require("../../userbots/clientManager");
const bulkState = require("./bulkState");

let session = {
  allAccounts: [], // semua akun (hasil scan)
  selectedAccounts: [], // akun yang dipakai bulk
  currentIndex: 0,
};

/**
 * Set semua akun yang tersedia
 * (dipanggil dari UI / list akun)
 */
function setAllAccounts(accounts) {
  if (!Array.isArray(accounts)) {
    throw new Error("accounts harus array");
  }

  const normalized = accounts
    .map((acc) => {
      if (typeof acc === "string") return acc;
      if (acc && typeof acc === "object") return acc.phone;
      return null;
    })
    .map((phone) => String(phone || "").trim())
    .filter(Boolean);

  session.allAccounts = [...new Set(normalized)];
}

/**
 * Pilih akun berdasarkan range
 * range:
 *  - "all"
 *  - { start: number, end: number }
 */
function selectRange(range) {
  if (range === "all") {
    session.selectedAccounts = [...session.allAccounts];
  } else {
    const { start, end } = range;
    if (!Number.isInteger(start) || !Number.isInteger(end)) {
      throw new Error("Range akun tidak valid");
    }
    if (start < 1 || end < start) {
      throw new Error("Range akun tidak valid");
    }
    session.selectedAccounts = session.allAccounts.slice(start - 1, end);
  }

  if (!session.selectedAccounts.length) {
    throw new Error("Range tidak menghasilkan akun");
  }

  session.currentIndex = 0;
}

/**
 * Ambil akun yang sedang diproses
 */
function getCurrentAccount() {
  return session.selectedAccounts[session.currentIndex] || null;
}

/**
 * Lanjut ke akun berikutnya
 */
function nextAccount() {
  session.currentIndex += 1;
}

/**
 * Info progress akun
 */
function getProgress() {
  return {
    current: session.currentIndex + 1,
    total: session.selectedAccounts.length,
  };
}

/**
 * Ambil semua akun terpilih
 */
function getSelectedAccounts() {
  return session.selectedAccounts;
}

/**
 * Reset session bulk
 */
function reset() {
  session = {
    allAccounts: [],
    selectedAccounts: [],
    currentIndex: 0,
  };
}

/**
 * Load client untuk 1 akun
 */
async function loadClientForAccount(phone) {
  if (!phone) throw new Error("Nomor akun kosong");
  return loadClient(phone);
}

/**
 * Ambil target kontak untuk client aktif
 * - skip bot/deleted
 * - limit mengikuti bulkState.limitPerAccount
 */
async function getTargetsForClient(client) {
  if (!client) throw new Error("Client kosong");

  const result = await client.invoke(new Api.contacts.GetContacts({ hash: 0 }));
  let targets = (result.users || [])
    .filter((u) => u && !u.bot && !u.deleted)
    .map((u) => ({
      id: u.id,
      username: u.username || null,
      firstName: u.firstName || null,
      lastName: u.lastName || null,
    }));

  const { limitPerAccount } = bulkState.getState();
  if (typeof limitPerAccount === "number" && limitPerAccount > 0) {
    targets = targets.slice(0, limitPerAccount);
  }

  return targets;
}

module.exports = {
  setAllAccounts,
  selectRange,
  getCurrentAccount,
  nextAccount,
  getProgress,
  getSelectedAccounts,
  reset,
  loadClient: loadClientForAccount,
  getTargetsForClient,
};
