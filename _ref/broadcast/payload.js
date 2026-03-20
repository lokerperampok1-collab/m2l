// broadcast/payload.js
const fs = require("fs");
const path = require("path");

const FILE = path.join(__dirname, "payload.json");

function saveText(text) {
  fs.writeFileSync(FILE, JSON.stringify({ type: "text", text }, null, 2));
}

function savePhoto({ filePath, caption }) {
  fs.writeFileSync(
    FILE,
    JSON.stringify({ type: "photo", filePath, caption }, null, 2)
  );
}

function get() {
  if (!fs.existsSync(FILE)) return null;
  return JSON.parse(fs.readFileSync(FILE, "utf8"));
}

function exists() {
  return fs.existsSync(FILE);
}

function clear() {
  if (fs.existsSync(FILE)) fs.unlinkSync(FILE);
}

module.exports = { saveText, savePhoto, get, exists, clear };
