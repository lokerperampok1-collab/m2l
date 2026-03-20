// broadcast/targets.js
const fs = require("fs");
const path = require("path");
const { Api } = require("telegram");

const TARGETS_FILE = path.join(__dirname, "targets.json");

// ====== Internal Helper ======

function writeTargets(list) {
  fs.writeFileSync(TARGETS_FILE, JSON.stringify(list, null, 2));
}

function readTargets() {
  if (!fs.existsSync(TARGETS_FILE)) return [];
  try {
    const raw = fs.readFileSync(TARGETS_FILE, "utf-8");
    return JSON.parse(raw);
  } catch (e) {
    return [];
  }
}

// ====== Public API ======

/**
 * Generate target list dari kontak mutual
 * @param {TelegramClient} client - GramJS client aktif
 */
async function generate(client) {
  if (!client) throw new Error("Telegram client is required");

  const result = await client.invoke(
    new Api.contacts.GetContacts({
      hash: 0,
    })
  );

  const users = result.users || [];

  const targets = users
    .filter((u) => {
      if (!u) return false;
      if (u.bot) return false;
      if (u.deleted) return false;

      // MUTUAL ONLY (paling aman)
      if (!u.mutualContact) return false;

      return true;
    })
    .map((u) => ({
      id: u.id,
      username: u.username || null,
      firstName: u.firstName || null,
      lastName: u.lastName || null,
    }));

  writeTargets(targets);
  return targets;
}

/**
 * Load target list yang sudah ada
 */
function load() {
  return readTargets();
}

/**
 * Clear targets (opsional, untuk reset)
 */
function clear() {
  if (fs.existsSync(TARGETS_FILE)) {
    fs.unlinkSync(TARGETS_FILE);
  }
}

module.exports = {
  generate,
  load,
  clear,
};