let botInstance = null;

function setBot(bot) {
  botInstance = bot;
}

function getBot() {
  return botInstance;
}

/**
 * Fungsi untuk mengirim pesan ke banyak admin sekaligus
 */
async function pushAccountUpdate(admins, message) {
  if (!botInstance) {
    console.error("❌ Bot instance belum di-set di botPush.js");
    return;
  }

  for (const adminId of admins) {
    try {
      await botInstance.telegram.sendMessage(adminId, message, { parse_mode: "HTML" });
    } catch (e) {
      console.error(`❌ Gagal kirim push ke admin ${adminId}:`, e.message);
    }
  }
}

module.exports = {
  setBot,
  getBot,
  pushAccountUpdate // Tambahkan ini agar bisa dipanggil di server.js
};