// pm2 config for the WhatsApp bridge. One app per deployment; each needs its own .env
// (or env block) with its own BACKEND_URL / WA_BOT_SECRET / AUTH_DIR.
// pm2 cannot infer the interpreter reliably on this box, so it is explicit.
//
//   pm2 start ecosystem.config.cjs && pm2 save
module.exports = {
  apps: [
    {
      name: 'wms-wa-bridge',
      cwd: __dirname,
      script: 'bridge.js',
      interpreter: 'node',
      max_memory_restart: '300M',
      restart_delay: 5000,
      autorestart: true,
      time: true,
    },
  ],
};
