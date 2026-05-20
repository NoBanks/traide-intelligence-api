// PM2 ecosystem config for TRAIDE Intelligence API.
//
// Log paths use the default PM2 location (~/.pm2/logs/<app>-{out,error}.log) so
// pm2-logrotate manages them automatically. Custom paths are explicitly avoided
// per the global guard-write.sh rule about ecosystem configs (Apr 30 2026 incident).
//
// Start: pm2 start ecosystem.config.cjs && pm2 save
// Logs:  pm2 logs traide-intelligence-api
// Stop:  pm2 stop traide-intelligence-api

module.exports = {
  apps: [
    {
      name: "traide-intelligence-api",
      cwd: "/Users/nobanksnearby/Documents/traide-intelligence-api",
      script: ".venv/bin/uvicorn",
      args: "src.api:app --host 127.0.0.1 --port 7333",
      interpreter: "none",
      max_memory_restart: "500M",
      restart_delay: 5000,
      max_restarts: 10,
      min_uptime: 30000,
      autorestart: true,
    },
  ],
};
