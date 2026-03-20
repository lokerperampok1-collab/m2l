require('dotenv').config();

module.exports = {
  apiId: process.env.API_ID,
  apiHash: process.env.API_HASH,
  botToken: process.env.BOT_TOKEN,

  webPort: 3005,
  addDelay: 300, 
  admins: [8474188188] 
};