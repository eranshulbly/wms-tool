// pm2 config for Ebco's WhatsApp bridge (the TAT bot). Its .env sits next to this file.
// pm2 cannot infer the interpreter reliably on these boxes, so it is explicit.
//
//   pm2 start ecosystem.config.cjs && pm2 save
module.exports = {
  apps: [
    {
      name: 'ebco-wa-bridge',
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
