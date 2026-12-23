/* Final milestone pages: driver dashboard, inspections, profile, settings, notifications,
   plus rebuilt Fleet, User Management, Analytics (3 dashboards) and Reports (CSV / Excel / PDF). */
const ROUTE_NAMES = { shortest: "Shortest", fastest: "Fastest", avoid: "Traffic avoidance", fuel: "Fuel efficient" };
const roleBadge = r => badge(ROLE_LABEL[r] || r);
const FUELS = ["Diesel", "Petrol", "CNG", "Electric"];

/* ---------- profile and settings (every role) ---------- */
async function profile(el) {
  const p = await api("/api/profile");
  el.innerHTML = `<h2>My profile</h2><p class="sub">Your details and what your role allows.</p><div class="grid3"><div class="card"><h3>Details</h3><form id="pf">
  <label>Full name</label><input name="full_name" value="${esc(p.full_name)}" required>
  <div class="row2"><div><label>Email</label><input name="email" type="email" value="${esc(p.email)}"></div><div><label>Phone</label><input name="phone" value="${esc(p.phone)}"></div></div>
  <div class="row2"><div><label>Username</label><input value="${esc(p.username)}" disabled></div><div><label>Role</label><input value="${p.role_label}" disabled></div></div>
  ${p.driver ? `<div class="row2"><div><label>Licence number</label><input value="${esc(p.driver.license_no)}" disabled></div><div><label>Assigned vehicle</label><input value="${esc(p.driver.vehicle || "None")}" disabled></div></div>` : ""}
  <button class="btn full">Save profile</button></form></div>
  <div class="card"><h3>${p.role_label}: what you can do</h3><ul class="perm">${p.permissions.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div></div>`;
  $("pf").onsubmit = e => { e.preventDefault(); act(async () => { await api("/api/profile", "PUT", Object.fromEntries(new FormData(e.target))); $("mn").textContent = e.target.full_name.value; }, "Profile saved", () => { }); };
}

async function settings(el) {
  const p = await api("/api/profile");
  const sw = (id, label, on, hint) => `<label style="display:flex;gap:10px;align-items:center;font-weight:600"><input type="checkbox" id="${id}" ${on ? "checked" : ""} style="width:auto"> ${label}</label><small style="color:var(--mute);display:block;margin:2px 0 10px 28px">${hint}</small>`;
  el.innerHTML = `<h2>Account settings</h2><p class="sub">Password and notification preferences.</p><div class="grid2">
  <div class="card"><h3>Change password</h3><form id="pw"><label>Current password</label><input type="password" name="old_password" required autocomplete="current-password">
  <label>New password (8+ characters)</label><input type="password" name="new_password" minlength="8" required autocomplete="new-password"><label>Repeat new password</label><input type="password" name="again" required autocomplete="new-password">
  <button class="btn full">Update password</button></form></div>
  <div class="card"><h3>Notification channels</h3>${sw("ne", "Email", p.notify_email, p.email ? "Sent to " + esc(p.email) : "Add an email on your profile first")}
  ${sw("ns", "SMS", p.notify_sms, p.phone ? "Sent to " + esc(p.phone) : "Add a phone number on your profile first")}${sw("np", "Push (browser)", p.notify_push, "Pop-up while FleetFlow is open in your browser")}
  <div class="btnrow"><button class="btn" id="sv">Save preferences</button><button class="btn ghost" id="bn">Enable browser pop-ups</button></div>
  <p style="color:var(--mute);font-size:12px;margin-top:12px">In-app notifications are always on. Email and SMS are sent when the server has SMTP / Twilio set up; otherwise they are recorded in demo mode.</p></div></div>`;
  $("pw").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    if (f.new_password !== f.again) return toast("The new passwords do not match", true);
    act(async () => { await api("/api/password/change", "POST", { old_password: f.old_password, new_password: f.new_password }); e.target.reset(); }, "Password updated", () => { }); };
  $("sv").onclick = () => act(() => api("/api/settings", "PUT", { notify_email: $("ne").checked, notify_sms: $("ns").checked, notify_push: $("np").checked }), "Preferences saved", () => { });
  $("bn").onclick = async () => { if (!("Notification" in window)) return toast("This browser does not support pop-ups", true); toast((await Notification.requestPermission()) === "granted" ? "Browser pop-ups enabled" : "Pop-ups were not allowed", false); };
}

/* ---------- notifications ---------- */
async function notifications(el, all) {
  const list = await api("/api/notifications" + (all ? "?all=1" : ""));
  el.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px"><div><h2>Notifications</h2><p class="sub">Status updates, route changes, assignments, delays and maintenance, with the channels used.</p></div>
  <div class="btnrow">${isMgr() ? `<button class="btn ghost" id="ev">${all ? "Show mine" : "Show everyone's"}</button>` : ""}<button class="btn ghost" id="ra">Mark all read</button></div></div>
  <div class="card">${list.map(n => `<div class="nrow ${n.is_read ? "" : "unread"}"><div style="display:flex;justify-content:space-between;gap:10px"><b>${esc(n.subject)}${all ? ` <small style="font-weight:400;color:var(--mute)">to ${esc(n.recipient)}</small>` : ""}</b><small>${fmtDT(n.created_at)}</small></div>
  <div>${esc(n.body)}</div><small style="color:var(--mute)">${esc(n.channels)}</small> ${n.is_read || all ? "" : `<button class="btn ghost sm" data-r="${n.id}" style="margin-left:8px">Read</button>`}</div>`).join("") || '<div class="empty">No notifications yet</div>'}</div>`;
  const again = () => notifications(el, all);
  if ($("ev")) $("ev").onclick = () => notifications(el, !all);
  $("ra").onclick = () => act(() => api("/api/notifications/read-all", "POST"), "All marked read", again);
  el.querySelectorAll("[data-r]").forEach(b => b.onclick = () => act(() => api(`/api/notifications/${b.dataset.r}/read`, "POST"), "Marked read", again));
}
let seenNotif = null;
async function notifPoll() {
  if (typeof user === "undefined" || !user || !tok()) return;
  try {
    const list = await api("/api/notifications?unread=1"), link = document.querySelector('.nav a[data-p="notifications"]');
    if (link) { link.querySelector(".nbadge")?.remove(); if (list.length) link.insertAdjacentHTML("beforeend", `<span class="nbadge">${list.length}</span>`); }
    const top = list.length ? Math.max(...list.map(n => n.id)) : 0;
    if (seenNotif !== null && "Notification" in window && Notification.permission === "granted") list.filter(n => n.id > seenNotif && n.push).forEach(n => new Notification(n.subject, { body: n.body }));
    seenNotif = Math.max(seenNotif ?? 0, top);
  } catch { }
}
setInterval(notifPoll, 8000); setTimeout(notifPoll, 1800);

/* ---------- inspections ---------- */
const checkGrid = (checks, id) => `<div class="checks" id="${id}">${Object.entries(checks).map(([k, l]) => `<label><input type="checkbox" data-k="${k}" checked> ${l} OK</label>`).join("")}</div>`;
const readChecks = id => Object.fromEntries([...document.querySelectorAll(`#${id} input`)].map(i => [i.dataset.k, i.checked]));
async function inspections(el) {
  const [r, vs] = await Promise.all([api("/api/inspections"), api("/api/vehicles")]);
  el.innerHTML = `<h2>Vehicle inspections</h2><p class="sub">Record an inspection. Any failed check books the matching maintenance service automatically.</p><div class="grid3">
  <div class="card"><h3>Inspection history</h3><div class="tbl"><table><tr><th>Date</th><th>Vehicle</th><th>By</th><th>Result</th><th>Failed checks</th></tr>
  ${r.rows.map(i => `<tr><td>${i.insp_date}</td><td><b>${i.reg_no}</b></td><td>${esc(i.inspector)}</td><td>${badge(i.result)}</td><td><small>${Object.entries(i.checks).filter(([, v]) => !v).map(([k]) => r.checks[k]).join(", ") || "-"}</small></td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>New inspection</h3><form id="if"><label>Vehicle</label><select name="vehicle_id">${vs.map(v => `<option value="${v.id}">${v.reg_no}</option>`).join("")}</select>
  <label>Untick anything that fails</label>${checkGrid(r.checks, "ck")}<label>Odometer (km)</label><input type="number" name="odometer_km" min="0"><label>Notes</label><input name="notes"><button class="btn full">Save inspection</button></form></div></div>`;
  $("if").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    act(async () => { const res = await api("/api/inspections", "POST", { vehicle_id: +f.vehicle_id, checks: readChecks("ck"), odometer_km: +f.odometer_km || null, notes: f.notes });
      toast(res.result === "Passed" ? "Inspection passed" : "Needs attention. Booked: " + (res.services_booked.join(", ") || "already scheduled"), res.result !== "Passed"); }, "Inspection saved", () => inspections(el)); };
}

/* ---------- driver dashboard ---------- */
async function me(el) {
  const d = await api("/api/driver/me"), p = d.performance, v = d.vehicle;
  const CK = { brakes: "Brakes", tires: "Tires", lights: "Lights", engine_oil: "Engine oil", fluids: "Fluids / coolant", steering: "Steering", wipers_horn: "Wipers and horn", body: "Body and mirrors" };
  const next = s => ({ Assigned: [["In Transit", "▶ Start"]], "In Transit": [["Delivered", "✓ Delivered"], ["Delayed", "⚠ Report delay"]], Delayed: [["In Transit", "↻ Resume"], ["Delivered", "✓ Delivered"]] }[s] || []);
  el.innerHTML = `<h2>Hello, ${esc(d.driver.name.split(" ")[0])}</h2><p class="sub">Your vehicle, shipments and daily tasks.</p>
  <div class="kpis">${kpi("Performance score", p.score, 1)}${kpi("Attendance", p.attendance_rate + "%")}${kpi("Trips completed", p.trips_completed)}${kpi("Km driven", p.km_driven)}${kpi("Today", p.today)}</div>
  <div class="grid2"><div class="card"><h3>My vehicle</h3>${v ? `<div class="stats"><div class="stat"><span>Registration</span><b>${v.reg_no}</b></div><div class="stat"><span>Type</span><b>${v.type}</b></div><div class="stat"><span>Fuel</span><b>${v.fuel_type}</b></div><div class="stat"><span>Status</span><b>${v.status}</b></div></div>` : '<div class="empty">No vehicle assigned yet. Ask your dispatcher.</div>'}
  <button class="btn full" id="ci" ${p.today === "Present" ? "disabled" : ""}>${p.today === "Present" ? "✓ Checked in today" : "Check in for today"}</button></div>
  <div class="card"><h3>My shipments</h3><div class="tbl"><table><tr><th>#</th><th>Route</th><th>Status</th><th></th></tr>${d.shipments.map(s => `<tr class="click" data-id="${s.id}"><td><b>#${s.id}</b></td><td>${esc(s.origin)} → ${esc(s.destination)}</td><td>${badge(s.status)}</td>
  <td class="btnrow">${next(s.status).map(([st, l]) => `<button class="btn sm ${st === "Delayed" ? "ghost" : ""}" data-s="${s.id}" data-st="${st}">${l}</button>`).join("")}</td></tr>`).join("") || '<tr><td colspan="4" class="empty">No shipments assigned</td></tr>'}</table></div></div></div>
  <div class="charts"><div class="card"><h3>Pre-trip inspection</h3>${v ? `<form id="pi">${checkGrid(CK, "pk")}<label>Odometer (km)</label><input type="number" name="odometer_km" min="0"><label>Notes</label><input name="notes"><button class="btn full">Submit inspection</button></form>
  ${d.last_inspection ? `<p style="color:var(--mute);font-size:12px">Last inspection: ${d.last_inspection.insp_date} · ${d.last_inspection.result}</p>` : ""}` : '<div class="empty">You need an assigned vehicle</div>'}</div>
  <div class="card"><h3>Log fuel</h3>${v ? `<form id="ff2"><div class="row2"><div><label>Litres</label><input type="number" step="0.1" min="0.1" name="litres" required></div><div><label>Cost (₹)</label><input type="number" min="0" name="cost" required></div></div>
  <label>Odometer (km)</label><input type="number" min="1" name="odometer_km" required><button class="btn full">Save fill-up</button></form>` : '<div class="empty">You need an assigned vehicle</div>'}</div>
  <div class="card"><h3>Maintenance for my vehicle</h3>${d.maintenance.slice(0, 6).map(m => `<div class="stop"><div><b>${m.category}</b> ${badge(m.effective_status)}<br><small>${m.scheduled_date}</small></div></div>`).join("") || '<div class="empty">Nothing scheduled</div>'}</div></div>`;
  const again = () => me(el);
  el.querySelectorAll("tr.click").forEach(r => r.onclick = e => { if (!e.target.closest("button")) openTrack(r.dataset.id); });
  el.querySelectorAll("[data-s]").forEach(b => b.onclick = () => act(() => api(`/api/shipments/${b.dataset.s}/status`, "POST", { status: b.dataset.st }), "Shipment updated: " + b.dataset.st, again));
  if ($("ci")) $("ci").onclick = () => act(() => api("/api/driver/attendance", "POST"), "Checked in. Have a safe trip!", again);
  if ($("pi")) $("pi").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    act(async () => { const r = await api("/api/driver/inspection", "POST", { checks: readChecks("pk"), odometer_km: +f.odometer_km || null, notes: f.notes });
      toast(r.result === "Passed" ? "Inspection passed" : "Reported: " + r.failed.join(", ") + ". Maintenance booked.", r.result !== "Passed"); }, "Inspection submitted", again); };
  if ($("ff2")) $("ff2").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    act(() => api("/api/driver/fuel", "POST", { litres: +f.litres, cost: +f.cost, odometer_km: +f.odometer_km }), "Fuel logged", again); };
}

/* ---------- fleet management (vehicle info, assigned driver, availability) ---------- */
async function fleet(el) {
  const f = await api("/api/fleet"), s = f.summary;
  el.innerHTML = `<h2>Fleet management</h2><p class="sub">Vehicle information, assigned drivers and availability.</p>
  <div class="kpis">${kpi("Vehicles", s.total)}${kpi("Available", s.available, 1)}${kpi("On trip", s.on_trip)}${kpi("In maintenance", s.maintenance)}${kpi("Utilization", s.utilization_pct + "%")}</div>
  <div class="grid3"><div class="card"><h3>Vehicles</h3><div class="tbl"><table><tr><th>Vehicle ID</th><th>Registration</th><th>Type</th><th>Capacity</th><th>Fuel type</th><th>Assigned driver</th><th>Status</th></tr>
  ${f.vehicles.map(v => `<tr><td>${v.vehicle_code}</td><td><b>${v.reg_no}</b></td><td>${v.type}</td><td>${v.capacity_kg} kg</td><td>${isMgr() ? `<select data-f="${v.id}">${FUELS.map(x => `<option ${x === v.fuel_type ? "selected" : ""}>${x}</option>`).join("")}</select>` : v.fuel_type}</td>
  <td>${esc(v.driver || "Unassigned")}</td><td>${badge(v.status)}${v.has_active_shipment ? " <small>active shipment</small>" : ""}</td></tr>`).join("")}</table></div></div>
  ${isMgr() ? `<div class="card"><h3>Register a vehicle</h3><form id="vf"><label>Registration number</label><input name="reg_no" required placeholder="TRK-110"><label>Type</label><select name="type"><option>Truck</option><option>Van</option><option>Mini Bus</option><option>Car</option></select>
  <label>Capacity (kg)</label><input name="capacity_kg" type="number" min="1" required><label>Fuel type</label><select name="fuel_type">${FUELS.map(x => `<option>${x}</option>`).join("")}</select><button class="btn full">Register vehicle</button></form></div>` : ""}</div>`;
  const again = () => fleet(el);
  el.querySelectorAll("[data-f]").forEach(s => s.onchange = () => act(() => api(`/api/vehicles/${s.dataset.f}/meta`, "PUT", { fuel_type: s.value }), "Fuel type updated", again));
  if ($("vf")) $("vf").onsubmit = e => { e.preventDefault(); const b = Object.fromEntries(new FormData(e.target)); b.capacity_kg = +b.capacity_kg; act(() => api("/api/fleet/register", "POST", b), "Vehicle registered", again); };
}

/* ---------- user management (Administrator only) ---------- */
async function users(el) {
  const [u, ds] = await Promise.all([api("/api/users"), api("/api/drivers")]);
  const dn = id => (ds.find(d => d.id === id) || {}).name;
  el.innerHTML = `<h2>User management</h2><p class="sub">Create accounts, choose roles and reset passwords. Only the Administrator can do this.</p><div class="grid3"><div class="card"><h3>Accounts</h3><div class="tbl"><table>
  <tr><th>Name</th><th>Username</th><th>Role</th><th>Driver record</th><th>Email</th><th></th></tr>${u.map(x => `<tr><td><b>${esc(x.full_name)}</b></td><td>${esc(x.username)}</td><td>${roleBadge(x.role)}</td><td>${esc(dn(x.driver_id) || "-")}</td><td><small>${esc(x.email || "-")}</small></td>
  <td class="btnrow"><button class="btn ghost sm" data-p="${x.id}">Reset password</button>${x.id !== user.id ? `<button class="btn ghost sm" data-d="${x.id}">Delete</button>` : ""}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>Add a user</h3><form id="uf"><label>Full name</label><input name="full_name" required><label>Username</label><input name="username" required><label>Password (8+ characters)</label><input name="password" type="password" minlength="8" required>
  <label>Role</label><select name="role" id="ur">${["dispatcher", "manager", "admin", "driver"].map(r => `<option value="${r}">${ROLE_LABEL[r]}</option>`).join("")}</select>
  <div id="dr" class="hide"><label>Driver record</label><select name="driver_id">${ds.filter(d => !u.some(x => x.driver_id === d.id)).map(d => `<option value="${d.id}">${esc(d.name)}</option>`).join("")}</select></div>
  <div class="row2"><div><label>Email</label><input name="email" type="email"></div><div><label>Phone</label><input name="phone"></div></div><button class="btn full">Add user</button></form></div></div>`;
  const again = () => users(el);
  $("ur").onchange = () => $("dr").classList.toggle("hide", $("ur").value !== "driver");
  $("uf").onsubmit = e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); if (f.role !== "driver") delete f.driver_id; else f.driver_id = +f.driver_id; act(() => api("/api/users", "POST", f), "User added", again); };
  el.querySelectorAll("[data-p]").forEach(b => b.onclick = () => { const pw = prompt("New password for this user (8+ characters):"); if (pw) act(() => api(`/api/users/${b.dataset.p}/reset-password`, "POST", { password: pw }), "Password reset", again); });
  el.querySelectorAll("[data-d]").forEach(b => b.onclick = () => { if (confirm("Delete this account?")) act(() => api(`/api/users/${b.dataset.d}`, "DELETE"), "Account deleted", again); });
}

/* ---------- analytics: Fleet, Logistics and Admin dashboards ---------- */
async function analytics(el, tab) {
  tab = tab || sessionStorage.getItem("atab") || "fleet";
  const [a, x, maint] = await Promise.all([api("/api/analytics"), api("/api/analytics/extra"), api("/api/maintenance")]);
  const sys = isMgr() ? await api("/api/system").catch(() => null) : null;
  if (tab === "admin" && !isMgr()) tab = "fleet";
  const tabs = [["fleet", "Fleet dashboard"], ["logistics", "Logistics dashboard"], ...(isMgr() ? [["admin", "Admin dashboard"]] : [])];
  const F = a.fleet, L = a.logistics, M = a.maintenance, E = x.eta;
  let body = "", draw = () => { };
  if (tab === "fleet") {
    const up = maint.filter(m => m.status === "Scheduled").sort((p, q) => p.scheduled_date.localeCompare(q.scheduled_date)).slice(0, 6);
    body = `<div class="kpis">${kpi("Active vehicles", x.active_vehicles + " / " + F.total, 1)}${kpi("Fleet utilization", F.utilization_pct + "%")}${kpi("Available now", F.by_status.Available || 0)}${kpi("Total fuel", a.fuel.total_litres + " L")}${kpi("Avg efficiency", a.fuel.avg_km_per_l + " km/L")}</div>
    <div class="charts">${chartCard("f1", "Vehicle status overview")}${chartCard("f2", "Fuel consumption by week (litres)")}${chartCard("f3", "Fuel efficiency by vehicle (km/L)")}
    <div class="card"><h3>Upcoming maintenance schedule</h3>${up.map(m => `<div class="stop"><div><b>${m.reg_no}</b> · ${m.category} ${badge(m.effective_status)}<br><small>${m.scheduled_date}</small></div></div>`).join("") || '<div class="empty">Nothing scheduled</div>'}</div></div>`;
    draw = () => { mkChart("f1", "doughnut", Object.keys(F.by_status), [{ data: Object.values(F.by_status) }]); mkChart("f2", "line", a.fuel.weekly.map(w => w.week), [{ label: "Litres", data: a.fuel.weekly.map(w => w.litres) }]);
      mkChart("f3", "bar", a.fuel.per_vehicle.map(p => p.reg_no), [{ label: "km/L", data: a.fuel.per_vehicle.map(p => p.km_per_l) }]); };
  } else if (tab === "logistics") {
    const rp = x.route_performance;
    body = `<div class="kpis">${kpi("Active shipments", x.active_shipments, 1)}${kpi("Delivery completion", L.completion_rate + "%")}${kpi("On-time deliveries", E.on_time_rate + "%")}${kpi("ETA accuracy", E.accuracy + "%")}${kpi("Avg delay", E.avg_delay_min + " min")}</div>
    <div class="charts">${chartCard("l1", "Shipments by status")}${chartCard("l2", "ETA: planned vs actual hours")}${chartCard("l3", "Shipments in the last 7 days")}
    <div class="card"><h3>Route performance</h3><div class="tbl"><table><tr><th>Route</th><th>Shipments</th><th>Avg km</th><th>Avg hours</th><th>Avg fuel</th></tr>${rp.map(r => `<tr><td><b>${ROUTE_NAMES[r.route]}</b></td><td>${r.shipments}</td><td>${r.avg_km}</td><td>${r.avg_hours}</td><td>${r.avg_fuel_l} L</td></tr>`).join("")}</table></div></div></div>`;
    draw = () => { mkChart("l1", "bar", Object.keys(L.by_status), [{ label: "Shipments", data: Object.values(L.by_status) }]);
      mkChart("l2", "bar", E.series.map(s => "#" + s.id), [{ label: "Planned (h)", data: E.series.map(s => s.planned_h) }, { label: "Actual (h)", data: E.series.map(s => s.actual_h) }]);
      mkChart("l3", "line", x.shipment_trend.map(d => d.day), [{ label: "Created", data: x.shipment_trend.map(d => d.created) }, { label: "Delivered", data: x.shipment_trend.map(d => d.delivered) }]); };
  } else {
    const dr = a.drivers;
    body = `<div class="kpis">${kpi("Avg API response", (sys ? sys.avg_ms : 0) + " ms", 1)}${kpi("95th percentile", (sys ? sys.p95_ms : 0) + " ms")}${kpi("Unread alerts", a.unread_alerts)}${kpi("Open maintenance", M.open)}${kpi("Drivers", dr.length)}</div>
    <div class="charts">${chartCard("m1", "Driver performance score")}${chartCard("m2", "Maintenance cost by month (₹)")}${chartCard("m3", "Maintenance by status")}${chartCard("m4", "Records in the system")}</div>
    <div class="card" style="margin-top:18px"><h3>Driver performance report</h3><div class="tbl"><table><tr><th>Driver</th><th>Vehicle</th><th>Attendance</th><th>Trips done</th><th>Km driven</th><th>Score</th></tr>${dr.map(d => `<tr><td><b>${esc(d.name)}</b></td><td>${d.vehicle || "-"}</td><td>${d.attendance_rate}%</td><td>${d.trips_completed}</td><td>${d.km_driven}</td><td><b>${d.score}</b></td></tr>`).join("")}</table></div></div>`;
    draw = () => { mkChart("m1", "bar", dr.map(d => d.name), [{ label: "Score", data: dr.map(d => d.score), backgroundColor: "#15a36b" }]);
      mkChart("m2", "bar", x.maintenance_trend.map(m => m.m), [{ label: "₹", data: x.maintenance_trend.map(m => m.cost) }]);
      mkChart("m3", "doughnut", Object.keys(M.by_status), [{ data: Object.values(M.by_status) }]);
      if (sys) mkChart("m4", "bar", Object.keys(sys.rows), [{ label: "Rows", data: Object.values(sys.rows), backgroundColor: "#0e1a2b" }]); };
  }
  el.innerHTML = `<h2>Analytics dashboards</h2><p class="sub">Fleet, logistics and admin views of the operation.</p><div class="tabs">${tabs.map(t => `<button class="tab ${t[0] === tab ? "on" : ""}" data-t="${t[0]}">${t[1]}</button>`).join("")}</div>${body}`;
  el.querySelectorAll(".tab").forEach(b => b.onclick = () => { sessionStorage.setItem("atab", b.dataset.t); analytics(el, b.dataset.t); });
  draw();
}

/* ---------- reports: CSV, Excel and PDF ---------- */
async function dlFile(kind, ext) {
  const r = await fetch(`/api/reports/${kind}.${ext}`, { headers: { Authorization: "Bearer " + tok() } });
  if (!r.ok) return toast("You are not allowed to download this report", true);
  const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = `fleetflow_${kind}.${ext}`; a.click();
}
async function reports(el) {
  const R = [["fleet_utilization", "Fleet utilization", 1], ["fuel", "Fuel consumption", 0], ["maintenance", "Maintenance", 0], ["drivers", "Driver performance", 0], ["deliveries", "Delivery performance", 1], ["shipment_history", "Shipment history", 1]]
    .filter(r => isMgr() || r[2]);
  const j = isMgr() ? await api("/api/jobs") : null;
  el.innerHTML = `<h2>Reports${isMgr() ? " and background jobs" : ""}</h2><p class="sub">Download reports as CSV, Excel or PDF.${isMgr() ? "" : " Your role can download delivery and fleet reports."}</p>
  <div class="card"><h3>Download reports</h3><div class="tbl"><table>${R.map(r => `<tr><td><b>${r[1]}</b></td><td class="btnrow"><button class="btn ghost sm" data-k="${r[0]}" data-e="csv">CSV</button><button class="btn dark sm" data-k="${r[0]}" data-e="xlsx">Excel</button><button class="btn sm" data-k="${r[0]}" data-e="pdf">PDF</button></td></tr>`).join("")}</table></div></div>
  ${j ? `<div class="card" style="margin-top:18px"><h3>Background jobs <small style="color:var(--mute);font-weight:400">· mode: ${j.mode}</small></h3>
  ${j.jobs.map(x => `<div class="alert"><b>${x.name}<br><small style="font-weight:400;color:var(--mute)">${x.description}</small></b><button class="btn sm" data-j="${x.name}">Run now</button></div>`).join("")}
  <h3 style="margin-top:20px">Recent runs</h3><div class="tbl"><table><tr><th>Time</th><th>Job</th><th>Triggered by</th><th>Result</th></tr>${j.runs.map(r => `<tr><td>${fmtDT(r.ran_at)}</td><td><b>${r.name}</b></td><td>${r.mode}</td><td><small>${esc(r.result)}</small></td></tr>`).join("")}</table></div></div>` : ""}`;
  el.querySelectorAll("[data-k]").forEach(b => b.onclick = () => dlFile(b.dataset.k, b.dataset.e));
  el.querySelectorAll("[data-j]").forEach(b => b.onclick = () => act(() => api(`/api/jobs/${b.dataset.j}/run`, "POST"), "Job executed", () => reports(el)));
}
