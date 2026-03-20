const { Telegraf } = require("telegraf");
const config = require("../config");

const bot = new Telegraf(config.botToken);

async function notifyAdmins(message) {
  if (!config.admins || config.admins.length === 0) return;

  for (const adminId of config.admins) {
    try {
      await bot.telegram.sendMessage(adminId, message, {
        parse_mode: "HTML",
        disable_web_page_preview: true,
      });
    } catch (err) {
      console.log("❌ gagal kirim notif ke admin:", adminId, err.message);
    }
  }
}

module.exports = { notifyAdmins };

