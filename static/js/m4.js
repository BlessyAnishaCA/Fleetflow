/* Milestone 4: System Monitoring page (admin / manager) */
const fmtUp = s => s >= 3600 ? Math.floor(s / 3600) + " h " + Math.floor(s % 3600 / 60) + " min" : s >= 60 ? Math.floor(s / 60) + " min " + (s % 60) + " s" : s + " s";
async function drawSystem(el) {
  const s = await api("/api/system");
  el.innerHTML = `<h2>System monitoring</h2><p class="sub">Live health of the platform. Refreshes every 5 seconds.</p>
  <div class="kpis"><div class="kpi hot"><span>Status</span><b>● Healthy</b></div>${kpi("Uptime", fmtUp(s.uptime_seconds))}${kpi("Avg API response", s.avg_ms + " ms")}${kpi("95th percentile", s.p95_ms + " ms")}
  ${kpi("Live tracking clients", s.websocket_clients)}${kpi("Database size", s.database_mb + " MB")}</div>
  <div class="grid2"><div class="card"><h3>Records in each table</h3><div class="tbl"><table><tr><th>Table</th><th>Rows</th></tr>
  ${Object.entries(s.rows).map(([k, v]) => `<tr><td><b>${k}</b></td><td>${v}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>Environment</h3><div class="stats"><div class="stat"><span>Python</span><b>${s.python}</b></div><div class="stat"><span>Platform</span><b>${s.platform}</b></div>
  <div class="stat"><span>Background jobs</span><b>${s.background_jobs}</b></div><div class="stat"><span>Database indexes</span><b>${s.indexes}</b></div>
  <div class="stat"><span>Requests measured</span><b>${s.requests_measured}</b></div></div>
  <p style="color:var(--mute);font-size:12px;margin-top:14px">Response times come from a middleware that times every API call. Health check for hosting platforms: <code>/health</code>.</p></div></div>`;
}
async function system(el) {
  await drawSystem(el);
  timers.push(setInterval(() => drawSystem(el).catch(() => { }), 5000));
}
