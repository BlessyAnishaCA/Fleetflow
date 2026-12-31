/* Milestone 3 pages: maintenance, driver assignment, fuel, analytics, alerts, reports & jobs */
const PAL = ["#ff7a1a", "#0e1a2b", "#2563eb", "#15a36b", "#e0364b", "#94a3b8"];
const CATS = ["Oil Change", "Tire Replacement", "Engine Service", "Brake Service", "General Inspection"];
const isMgr = () => ["admin", "manager"].includes(user.role);
const today = () => toLocalInput(new Date()).slice(0, 10);
function mkChart(id, type, labels, datasets) {
  const c = $(id); if (!c || !window.Chart) return;
  const old = Chart.getChart(c); if (old) old.destroy();
  datasets.forEach((d, i) => { if (type !== "line") d.backgroundColor = d.backgroundColor || (type === "doughnut" ? PAL : PAL[i % 6]); else { d.borderColor = PAL[i % 6]; d.tension = .3; } });
  new Chart(c, { type, data: { labels, datasets }, options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: datasets.length > 1 || type === "doughnut" } } } });
}
const chartCard = (id, title) => `<div class="card"><h3>${title}</h3><div class="chart"><canvas id="${id}"></canvas></div></div>`;
async function dl(kind) {
  const r = await fetch(`/api/reports/${kind}.csv`, { headers: { Authorization: "Bearer " + tok() } });
  const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = `fleetflow_${kind}.csv`; a.click();
}
const act = async (fn, msg, again) => { try { await fn(); toast(msg); again(); } catch (e) { toast(e.message, true); } };

/* ---------- maintenance ---------- */
async function maintenance(el) {
  const [list, health, vehicles] = await Promise.all([api("/api/maintenance"), api("/api/maintenance/health"), api("/api/vehicles")]);
  el.innerHTML = `<h2>Maintenance management</h2><p class="sub">Schedule services, track history and watch vehicle health. Alerts are raised automatically by background jobs.</p>
  <div class="kpis small">${health.map(h => `<div class="kpi ${h.label === "Critical" ? "hot" : ""}"><span>${h.reg_no} · ${h.label}</span><b>${h.score}</b><span>${h.overdue} overdue · ${h.due_soon} due soon</span></div>`).join("")}</div>
  <div class="grid3"><div class="card"><h3>Service schedule and history</h3><div class="tbl"><table><tr><th>Vehicle</th><th>Category</th><th>Date</th><th>Status</th><th>Cost</th><th></th></tr>
  ${list.map(m => `<tr><td><b>${m.reg_no}</b></td><td>${m.category}</td><td>${m.scheduled_date}${m.status === "Scheduled" ? `<br><small>${m.days_left < 0 ? -m.days_left + " days late" : "in " + m.days_left + " days"}</small>` : ""}</td><td>${badge(m.effective_status)}</td>
  <td>${m.cost != null ? "₹" + m.cost : m.est_cost ? "est ₹" + m.est_cost : "-"}</td><td class="btnrow">${isMgr() && m.status === "Scheduled" ? `<button class="btn ghost sm" data-s="${m.id}">Start</button>` : ""}${isMgr() && ["Scheduled", "In Service"].includes(m.status) ? `<button class="btn sm" data-c="${m.id}">Complete</button>` : ""}</td></tr>`).join("")}</table></div></div>
  ${isMgr() ? `<div class="card"><h3>Schedule maintenance</h3><form id="mf"><label>Vehicle</label><select name="vehicle_id">${vehicles.map(v => `<option value="${v.id}">${v.reg_no} · ${v.type}</option>`).join("")}</select>
  <label>Category</label><select name="category">${CATS.map(c => `<option>${c}</option>`).join("")}</select><label>Date</label><input type="date" name="scheduled_date" value="${today()}" required>
  <label>Estimated cost (₹)</label><input type="number" name="est_cost" min="0" value="0"><label>Notes</label><input name="notes"><button class="btn full">Schedule</button></form></div>` : ""}</div>`;
  const again = () => maintenance(el);
  el.querySelectorAll("[data-s]").forEach(b => b.onclick = () => act(() => api(`/api/maintenance/${b.dataset.s}/start`, "POST"), "Vehicle moved to Maintenance", again));
  el.querySelectorAll("[data-c]").forEach(b => b.onclick = () => {
    const cost = prompt("Final service cost (₹)?"); if (cost === null) return;
    act(() => api(`/api/maintenance/${b.dataset.c}/complete`, "POST", { cost: +cost || 0 }), "Service completed", again);
  });
  if ($("mf")) $("mf").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.vehicle_id = +f.vehicle_id; f.est_cost = +f.est_cost;
    act(() => api("/api/maintenance", "POST", f), "Maintenance scheduled", again); };
}

/* ---------- driver assignment ---------- */
async function driverops(el) {
  const [ds, vs, log] = await Promise.all([api("/api/driver-ops"), api("/api/vehicles"), api("/api/activity")]);
  el.innerHTML = `<h2>Driver assignment and monitoring</h2><p class="sub">Assign drivers to vehicles, mark attendance and track performance. Score = 50% attendance + 50% trips completed (4 trips = full marks).</p>
  <div class="card"><h3>Drivers</h3><div class="tbl"><table><tr><th>Driver</th><th>Assigned vehicle</th><th>Today</th><th>Attendance</th><th>Trips done</th><th>Active</th><th>Km driven</th><th>Score</th></tr>
  ${ds.map(d => `<tr><td><b>${esc(d.name)}</b><br><small>${esc(d.license_no)}</small></td><td>${d.vehicle ? `<b>${d.vehicle}</b> <button class="btn ghost sm" data-u="${d.id}">Unassign</button>` : "-"}</td><td>${badge(d.today)}</td>
  <td>${d.attendance_rate}%</td><td>${d.trips_completed}</td><td>${d.trips_active}</td><td>${d.km_driven} km</td><td><b>${d.score}</b></td></tr>`).join("")}</table></div></div>
  <div class="grid2" style="margin-top:18px"><div class="card"><h3>Assign a driver to a vehicle</h3><form id="af"><div class="row2"><div><label>Driver</label><select name="driver_id">${ds.map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select></div>
  <div><label>Vehicle</label><select name="vehicle_id">${vs.map(v => `<option value="${v.id}">${v.reg_no} (${v.status})</option>`).join("")}</select></div></div><button class="btn full">Assign driver</button></form>
  <h3 style="margin-top:22px">Mark attendance (today)</h3><form id="tf2"><div class="row2"><div><label>Driver</label><select name="driver_id">${ds.map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select></div>
  <div><label>Status</label><select name="status"><option>Present</option><option>Absent</option><option>Leave</option></select></div></div><button class="btn dark full">Save attendance</button></form></div>
  <div class="card"><h3>Activity log</h3>${log.map(a => `<div class="stop"><div><b>${esc(a.name)}</b><br><small>${esc(a.action)} · ${fmtDT(a.created_at)}</small></div></div>`).join("")}</div></div>`;
  const again = () => driverops(el);
  const send = (id, url, msg) => $(id).onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.driver_id = +f.driver_id; if (f.vehicle_id) f.vehicle_id = +f.vehicle_id; act(() => api(url, "POST", f), msg, again); };
  send("af", "/api/driver-assignments", "Driver assigned"); send("tf2", "/api/attendance", "Attendance saved");
  el.querySelectorAll("[data-u]").forEach(b => b.onclick = () => act(() => api(`/api/driver-assignments/${b.dataset.u}/end`, "POST"), "Driver unassigned", again));
}

/* ---------- fuel monitoring ---------- */
async function fuel(el) {
  const [a, logs, vs, ds] = await Promise.all([api("/api/analytics"), api("/api/fuel"), api("/api/vehicles"), api("/api/drivers")]);
  const f = a.fuel;
  el.innerHTML = `<h2>Fuel monitoring</h2><p class="sub">Fuel fill-ups, efficiency (km per litre) and cost per km for every vehicle.</p>
  <div class="kpis">${kpi("Total fuel", f.total_litres + " L")}${kpi("Total fuel cost", "₹" + f.total_cost.toLocaleString("en-IN"), 1)}${kpi("Avg efficiency", f.avg_km_per_l + " km/L")}${kpi("Avg cost per km", "₹" + f.avg_cost_per_km)}</div>
  <div class="charts">${chartCard("c1", "Weekly fuel consumption (litres)")}${chartCard("c2", "Efficiency by vehicle (km per litre)")}${chartCard("c3", "Fuel cost per vehicle (₹)")}</div>
  <div class="grid3" style="margin-top:18px"><div class="card"><h3>Recent fill-ups</h3><div class="tbl"><table><tr><th>Date</th><th>Vehicle</th><th>Driver</th><th>Litres</th><th>Cost</th><th>Odometer</th></tr>
  ${logs.slice(0, 15).map(l => `<tr><td>${l.log_date}</td><td><b>${l.reg_no}</b></td><td>${esc(l.driver || "-")}</td><td>${l.litres} L</td><td>₹${l.cost}</td><td>${l.odometer_km} km</td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>Log a fill-up</h3><form id="ff"><label>Vehicle</label><select name="vehicle_id">${vs.map(v => `<option value="${v.id}">${v.reg_no}</option>`).join("")}</select>
  <label>Driver</label><select name="driver_id"><option value="">-</option>${ds.map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select>
  <div class="row2"><div><label>Date</label><input type="date" name="log_date" value="${today()}" required></div><div><label>Fuel type</label><select name="fuel_type"><option>Diesel</option><option>Petrol</option><option>CNG</option></select></div></div>
  <div class="row2"><div><label>Litres</label><input type="number" step="0.1" min="0.1" name="litres" required></div><div><label>Cost (₹)</label><input type="number" min="0" name="cost" required></div></div>
  <label>Odometer (km)</label><input type="number" min="1" name="odometer_km" required><button class="btn full">Save fill-up</button></form></div></div>`;
  mkChart("c1", "line", f.weekly.map(w => w.week), [{ label: "Litres", data: f.weekly.map(w => w.litres) }]);
  mkChart("c2", "bar", f.per_vehicle.map(p => p.reg_no), [{ label: "km/L", data: f.per_vehicle.map(p => p.km_per_l) }]);
  mkChart("c3", "bar", f.per_vehicle.map(p => p.reg_no), [{ label: "₹", data: f.per_vehicle.map(p => p.cost), backgroundColor: "#0e1a2b" }]);
  $("ff").onsubmit = e => { e.preventDefault(); const b = Object.fromEntries(new FormData(e.target));
    ["vehicle_id", "odometer_km"].forEach(k => b[k] = +b[k]); b.driver_id = b.driver_id ? +b.driver_id : null; b.litres = +b.litres; b.cost = +b.cost;
    act(() => api("/api/fuel", "POST", b), "Fill-up saved", () => fuel(el)); };
}

/* ---------- analytics ---------- */
async function analytics(el) {
  const a = await api("/api/analytics"), L = a.logistics, F = a.fleet, M = a.maintenance;
  el.innerHTML = `<h2>Fleet and operations analytics</h2><p class="sub">Fleet performance, logistics, maintenance and driver dashboards in one place.</p>
  <div class="kpis">${kpi("Fleet utilization", F.utilization_pct + "%", 1)}${kpi("Delivery completion", L.completion_rate + "%")}${kpi("Avg planned trip time", fmtMin(L.avg_eta_minutes))}${kpi("Open maintenance", M.open)}${kpi("Unread alerts", a.unread_alerts)}</div>
  <div class="charts">${chartCard("a1", "Vehicle status overview")}${chartCard("a2", "Shipments by status")}${chartCard("a3", "Maintenance cost by category (₹)")}
  ${chartCard("a4", "Driver performance score")}${chartCard("a5", "Route choice used")}${chartCard("a6", "Traffic conditions applied")}</div>`;
  mkChart("a1", "doughnut", Object.keys(F.by_status), [{ data: Object.values(F.by_status) }]);
  mkChart("a2", "bar", Object.keys(L.by_status), [{ label: "Shipments", data: Object.values(L.by_status) }]);
  mkChart("a3", "bar", Object.keys(M.cost_by_category), [{ label: "₹", data: Object.values(M.cost_by_category) }]);
  mkChart("a4", "bar", a.drivers.map(d => d.name), [{ label: "Score", data: a.drivers.map(d => d.score), backgroundColor: "#15a36b" }]);
  mkChart("a5", "doughnut", Object.keys(L.route_choice), [{ data: Object.values(L.route_choice) }]);
  mkChart("a6", "doughnut", Object.keys(L.traffic), [{ data: Object.values(L.traffic) }]);
}

/* ---------- alerts ---------- */
async function alerts(el) {
  const list = await api("/api/alerts");
  el.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center"><div><h2>Alerts and notifications</h2><p class="sub">Maintenance, delivery, shipment and driver assignment alerts.</p></div><button class="btn ghost" id="ra">Mark all read</button></div>
  <div class="card">${list.map(x => `<div class="alert ${x.is_read ? "read" : ""}">${badge(x.severity)}<b>${esc(x.message)}</b><small>${esc(x.type)} · ${fmtDT(x.created_at)}</small>${x.is_read ? "" : `<button class="btn ghost sm" data-r="${x.id}">Read</button>`}</div>`).join("") || '<div class="empty">No alerts</div>'}</div>`;
  $("ra").onclick = () => act(() => api("/api/alerts/read-all", "POST"), "All alerts marked read", () => alerts(el));
  el.querySelectorAll("[data-r]").forEach(b => b.onclick = () => act(() => api(`/api/alerts/${b.dataset.r}/read`, "POST"), "Marked read", () => alerts(el)));
}

/* ---------- reports + jobs ---------- */
async function reports(el) {
  const j = await api("/api/jobs");
  const R = [["fleet_utilization", "Fleet utilization"], ["fuel", "Fuel consumption"], ["maintenance", "Maintenance"], ["drivers", "Driver performance"], ["deliveries", "Delivery performance"]];
  el.innerHTML = `<h2>Reports and background jobs</h2><p class="sub">Download operational reports (CSV opens in Excel) and run the automatic jobs.</p>
  <div class="card"><h3>Download reports</h3><div class="btnrow">${R.map(r => `<button class="btn dark" data-d="${r[0]}">⬇ ${r[1]}</button>`).join("")}</div></div>
  <div class="card" style="margin-top:18px"><h3>Background jobs <small style="color:var(--mute);font-weight:400">· mode: ${j.mode}</small></h3>
  ${j.jobs.map(x => `<div class="alert"><b>${x.name}<br><small style="font-weight:400;color:var(--mute)">${x.description}</small></b>${isMgr() ? `<button class="btn sm" data-j="${x.name}">Run now</button>` : ""}</div>`).join("")}
  <h3 style="margin-top:20px">Recent runs</h3><div class="tbl"><table><tr><th>Time</th><th>Job</th><th>Triggered by</th><th>Result</th></tr>${j.runs.map(r => `<tr><td>${fmtDT(r.ran_at)}</td><td><b>${r.name}</b></td><td>${r.mode}</td><td><small>${esc(r.result)}</small></td></tr>`).join("")}</table></div></div>`;
  el.querySelectorAll("[data-d]").forEach(b => b.onclick = () => dl(b.dataset.d));
  el.querySelectorAll("[data-j]").forEach(b => b.onclick = () => act(() => api(`/api/jobs/${b.dataset.j}/run`, "POST"), "Job executed", () => reports(el)));
}

/* unread-alert badge in the sidebar */
async function alertBadge() {
  const link = document.querySelector('.nav a[data-p="alerts"]'); if (!link || !tok()) return;
  try { const n = (await api("/api/alerts?unread=1")).length; link.querySelector(".nbadge")?.remove(); if (n) link.insertAdjacentHTML("beforeend", `<span class="nbadge">${n}</span>`); } catch { }
}
setInterval(alertBadge, 8000); setTimeout(alertBadge, 1500);
