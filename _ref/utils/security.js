const { Api } = require("telegram");
const fs = require("fs");
const path = require("path");

async function set2FA0707(client, phone, options = {}) {
  try {
    const jsonPath = path.join(__dirname, `../perampok/${phone}.json`);
    let currentPassword = null;
    const manualCurrentPassword =
      typeof options.currentPassword === "string"
        ? options.currentPassword
        : null;

    // 1. Ambil password lama dari file JSON nomor tersebut
    if (fs.existsSync(jsonPath)) {
      try {
        const data = JSON.parse(fs.readFileSync(jsonPath, "utf-8"));
        currentPassword = data.password || null;
      } catch (e) {
        console.log("Gagal baca JSON password lama");
      }
    }
    if (manualCurrentPassword != null) {
      currentPassword = manualCurrentPassword;
    }

    // 2. Cek status password saat ini dari Telegram
    const passwordInfo = await client.invoke(new Api.account.GetPassword());

    // Jika akun sudah punya 2FA, current password wajib benar.
    // Ambil dari JSON (field password) yang disimpan saat login.
    if (passwordInfo.hasPassword && !currentPassword) {
      return {
        success: false,
        error:
          "Akun ini sudah punya 2FA lama, tapi password lama tidak ditemukan di JSON.",
      };
    }

    // 3. Set password baru via helper resmi GramJS
    const newPassword = "0707";
    await client.updateTwoFaSettings({
      currentPassword: passwordInfo.hasPassword ? currentPassword : undefined,
      newPassword: newPassword,
      hint: "PASSOBIS OKKOE NURE",
    });

    // 4. Update file JSON biar password barunya kesimpen
    let data = {};
    if (fs.existsSync(jsonPath)) {
      data = JSON.parse(fs.readFileSync(jsonPath, "utf-8"));
    }
    data.password = newPassword;
    fs.writeFileSync(jsonPath, JSON.stringify(data, null, 2));

    return { success: true };
  } catch (e) {
    console.error("Gagal ganti 2FA:", e.message);
    return { success: false, error: e.message };
  }
}

module.exports = { set2FA0707 };
