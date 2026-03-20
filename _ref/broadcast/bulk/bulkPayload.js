// broadcast/bulk/bulkPayload.js
const fs = require("fs");
const path = require("path");

const FILE_PATH = path.join(__dirname, "bulkPayload.json");

/**
 * Simpan payload TEXT
 */
function saveText(text) {
  const payload = {
    type: "text",
    text,
    createdAt: Date.now(),
  };

  fs.writeFileSync(FILE_PATH, JSON.stringify(payload, null, 2));
}

/**
 * Simpan payload PHOTO (upload ulang)
 */
function savePhoto({ filePath, caption }) {
  if (!filePath) {
    throw new Error("filePath wajib untuk payload photo");
  }

  const payload = {
    type: "photo",
    filePath,
    caption: caption || "",
    createdAt: Date.now(),
  };

  fs.writeFileSync(FILE_PATH, JSON.stringify(payload, null, 2));
}

/**
 * Ambil payload
 */
function get() {
  if (!fs.existsSync(FILE_PATH)) return null;
  try {
    return JSON.parse(fs.readFileSync(FILE_PATH, "utf8"));
  } catch {
    return null;
  }
}

/**
 * Cek payload ada atau tidak
 */
function exists() {
  return fs.existsSync(FILE_PATH);
}

/**
 * Hapus payload
 */
function clear() {
  if (fs.existsSync(FILE_PATH)) {
    fs.unlinkSync(FILE_PATH);
  }
}

module.exports = {
  saveText,
  savePhoto,
  get,
  exists,
  clear,
};
