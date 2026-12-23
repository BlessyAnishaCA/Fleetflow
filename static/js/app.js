const STAFF = ["admin", "manager", "dispatcher"], MGR = ["admin", "manager"], DRV = ["driver"];
// 4th item = roles that see the page (mirrors app/rbac.py; the server enforces it too)
const NAV = [["me", "My Dashboard", "🏠", DRV],
  ["dashboard", "Dashboard", "▦", STAFF], ["shipments", "Shipments", "📦", STAFF], ["trips", "Trip Scheduling", "🗓", STAFF],
  ["planner", "Route Planner", "🧭", STAFF], ["live", "Live GPS Tracking", "📍", STAFF], ["fleet", "Fleet Management", "🚚", STAFF],
  ["drivers", "Driver Management", "🧑‍✈️", STAFF], ["maintenance", "Maintenance", "🛠", STAFF], ["inspections", "Inspections", "✅", STAFF],
  ["driverops", "Driver Assignment", "🪪", STAFF], ["fuel", "Fuel Monitoring", "⛽", STAFF], ["analytics", "Analytics", "📊", STAFF],
  ["alerts", "Alerts", "🔔", STAFF], ["reports", "Reports & Jobs", "🗂", STAFF], ["system", "System Monitoring", "🖥", MGR],
  ["users", "User Management", "👥", ["admin"]],
  ["notifications", "Notifications", "📨"], ["profile", "My Profile", "👤"], ["settings", "Account Settings", "⚙️"]];
let user, meta, timers = [], sock, map;
const $ = id => document.getElementById(id);
const openTrack = id => window.open("/track/" + id, "_blank");   // new tab with full shipment details

/* ---------- boot + login ---------- */
function closeMenu() { $("side").classList.remove("open"); $("scrim").classList.remove("open"); }
async function boot() {
  if (!tok()) { $("login").classList.remove("hide"); return; }
  try { user = await api("/api/me"); meta = await api("/api/meta"); } catch { return; }
  $("login").classList.add("hide"); $("shell").classList.remove("hide");
  $("mn").textContent = user.full_name; $("mr").textContent = ROLE_LABEL[user.role]; $("role").textContent = ROLE_LABEL[user.role];
  document.body.classList.toggle("monitor", user.role === "admin");
  $("nav").innerHTML = NAV.filter(n => !n[3] || n[3].includes(user.role))
    .map(n => `<a data-p="${n[0]}"><span>${n[2]}</span>${n[1]}</a>`).join("");
  $("nav").onclick = e => { const a = e.target.closest("a"); if (a) { location.hash = a.dataset.p; closeMenu(); } };
  $("menu").onclick = () => { $("side").classList.toggle("open"); $("scrim").classList.toggle("open"); };
  $("scrim").onclick = closeMenu;
  window.onhashchange = route; route();
}
$("lf").onsubmit = async e => {
  e.preventDefault();
  const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: $("lu").value, password: $("lp").value }) });
  const d = await r.json();
  if (!r.ok) { $("le").textContent = d.detail; return; }
  localStorage.setItem("ff_token", d.token); location.reload();
};
$("out").onclick = async () => { try { await api("/api/logout", "POST"); } catch { } localStorage.removeItem("ff_token"); location.reload(); };

function route() {
  timers.forEach(clearInterval); timers = [];
  if (sock) { sock.close(); sock = null; }
  if (map) { map.remove(); map = null; }
  const vis = NAV.filter(n => !n[3] || n[3].includes(user.role));
  const p = location.hash.slice(1) || vis[0][0];
  const item = vis.find(n => n[0] === p) || vis[0];
  document.querySelectorAll(".nav a").forEach(a => a.classList.toggle("on", a.dataset.p === item[0]));
  $("title").textContent = item[1];
  const pages = { dashboard, shipments, trips, planner, live, fleet, drivers, users, maintenance, driverops, fuel, analytics, alerts, reports, system, me, inspections, notifications, profile, settings };
  pages[item[0]]($("page")).catch(e => toast(e.message, true));
}
const opts = (arr, f) => arr.map(f).join("");
const kpi = (l, v, hot) => `<div class="kpi ${hot ? "hot" : ""}"><span>${l}</span><b>${v}</b></div>`;
const shipRow = s => `<tr class="click" data-id="${s.id}"><td><b>#${s.id}</b></td><td>${esc(s.customer)}</td><td>${esc(s.origin)} → ${esc(s.destination)}</td><td>${fmtDT(s.eta)}</td><td>${badge(s.status)}</td></tr>`;
function wireRows(el) { el.querySelectorAll("tr.click").forEach(r => r.onclick = e => { if (!e.target.closest("select,button")) openTrack(r.dataset.id); }); }

/* ---------- dashboard ---------- */
async function dashboard(el) {
  const [d, ships] = await Promise.all([api("/api/dashboard"), api("/api/shipments")]);
  el.innerHTML = `<h2>Operations overview</h2><p class="sub">Click any shipment to open its live tracking page in a new tab.</p>
  <div class="kpis">${kpi("Total shipments", d.shipments)}${kpi("In transit now", d.in_transit, 1)}${kpi("Delivered", d.delivered)}
  ${kpi("Vehicles free", d.vehicles_free + " / " + d.vehicles)}${kpi("Drivers", d.drivers)}</div>
  <div class="grid2"><div class="card"><h3>Live fleet map</h3><div id="map" class="map"></div></div>
  <div class="card"><h3>Recent shipments</h3><div class="tbl"><table><tr><th>ID</th><th>Customer</th><th>Route</th><th>ETA</th><th>Status</th></tr>${opts(ships.slice(0, 8), shipRow)}</table></div></div></div>`;
  wireRows(el); map = newMap("map");
  const markers = {};
  const draw = async () => {
    (await api("/api/shipments?status=In%20Transit,Delayed")).forEach(s => {
      const ll = [s.lat, s.lng];
      if (markers[s.id]) markers[s.id].setLatLng(ll);
      else markers[s.id] = L.marker(ll, { icon: truckIcon() }).addTo(map).bindTooltip(`#${s.id} ${s.vehicle}`).on("click", () => openTrack(s.id));
    });
  };
  await draw(); timers.push(setInterval(draw, 3000));
}

/* ---------- shipments ---------- */
const NEXT = { Created: ["Cancelled"], Assigned: ["In Transit", "Cancelled"], "In Transit": ["Delivered", "Delayed", "Cancelled"], Delayed: ["In Transit", "Delivered", "Cancelled"], Delivered: [], Cancelled: [] };
async function shipments(el) {
  const [ships, vehicles] = await Promise.all([api("/api/shipments"), api("/api/vehicles")]);
  const loc = opts(meta.locations, l => `<option>${l}</option>`);
  el.innerHTML = `<h2>Shipments</h2><p class="sub">Create a shipment, start it, then open tracking.</p>
  <div class="grid3"><div class="card"><h3>All shipments</h3><div class="tbl"><table>
  <tr><th>ID</th><th>Customer</th><th>Receiver</th><th>Pickup</th><th>Delivery</th><th>Pickup time</th><th>Status</th><th>Update</th><th></th></tr>
  ${ships.map(s => `<tr class="click" data-id="${s.id}"><td><b>#${s.id}</b></td><td>${esc(s.customer)}</td><td>${esc(s.receiver)}</td><td>${esc(s.origin)}</td><td>${esc(s.destination)}</td><td>${fmtDT(s.pickup_time)}</td><td>${badge(s.status)}</td>
  <td><select data-s="${s.id}"><option>${s.status}</option>${opts(NEXT[s.status], x => `<option>${x}</option>`)}</select></td>
  <td><button class="btn dark sm">View Tracking</button></td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>New shipment</h3><form id="sf">
  <label>Customer</label><input name="customer" required><label>Receiver</label><input name="receiver" required>
  <label>Pickup location</label><select name="origin">${loc}</select><label>Delivery location</label><select name="destination">${loc}</select>
  <label>Vehicle (optional)</label><select name="vehicle_id"><option value="">Assign later</option>${opts(vehicles.filter(v => v.status === "Available"), v => `<option value="${v.id}">${v.reg_no} · ${v.type}</option>`)}</select>
  <label>Pickup time</label><input name="pickup_time" type="datetime-local" value="${toLocalInput(new Date(Date.now() + 36e5))}" required>
  <button class="btn full">Create shipment</button></form></div></div>`;
  wireRows(el);
  el.querySelectorAll("tr.click .btn").forEach(b => b.onclick = e => { e.stopPropagation(); openTrack(b.closest("tr").dataset.id); });
  el.querySelectorAll("select[data-s]").forEach(sel => sel.onchange = async () => {
    try { await api(`/api/shipments/${sel.dataset.s}/status`, "POST", { status: sel.value }); toast("Status updated: " + sel.value); } catch (e) { toast(e.message, true); }
    shipments(el);
  });
  $("sf").onsubmit = async e => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    f.vehicle_id = f.vehicle_id ? +f.vehicle_id : null;
    try { await api("/api/shipments", "POST", f); toast("Shipment created"); shipments(el); } catch (er) { toast(er.message, true); }
  };
}

/* ---------- trips ---------- */
async function trips(el) {
  const [a, list] = await Promise.all([api("/api/availability"), api("/api/trips")]);
  el.innerHTML = `<h2>Trip scheduling</h2><p class="sub">Assign a shipment, vehicle and driver to a scheduled trip.</p>
  <div class="grid3"><div class="card"><h3>Schedule a new trip</h3><form id="tf">
  <label>Shipment</label><select name="shipment_id" required>${a.shipments.length ? opts(a.shipments, s => `<option value="${s.id}">#${s.id} · ${esc(s.origin)} → ${esc(s.destination)}</option>`) : "<option value=''>No unassigned shipments</option>"}</select>
  <div class="row2"><div><label>Available vehicle</label><select name="vehicle_id" required>${opts(a.vehicles, v => `<option value="${v.id}">${v.reg_no} · ${v.type}</option>`)}</select></div>
  <div><label>Driver</label><select name="driver_id" required>${opts(a.drivers, d => `<option value="${d.id}">${esc(d.name)}</option>`)}</select></div></div>
  <div class="row2"><div><label>Scheduled start</label><input type="datetime-local" name="start_time" required value="${toLocalInput(new Date(Date.now() + 36e5))}"></div>
  <div><label>Scheduled end</label><input type="datetime-local" name="end_time" required value="${toLocalInput(new Date(Date.now() + 9 * 36e5))}"></div></div>
  <button class="btn full">Schedule trip</button></form></div>
  <div class="card"><h3>Scheduling availability</h3><div class="stats">
  <div class="stat"><span>Unassigned shipments</span><b>${a.shipments.length}</b></div><div class="stat"><span>Available vehicles</span><b>${a.vehicles.length}</b></div>
  <div class="stat"><span>Active drivers</span><b>${a.drivers.length}</b></div><div class="stat"><span>Total scheduled trips</span><b>${a.total_trips}</b></div></div></div></div>
  <div class="card" style="margin-top:18px"><h3>Trips</h3><div class="tbl"><table><tr><th>Trip</th><th>Route</th><th>Vehicle / driver</th><th>Distance</th><th>Status</th><th></th></tr>
  ${list.map(t => `<tr class="click" data-id="${t.shipment_id}"><td><b>${t.code}</b><br><small>${fmtDT(t.start_time)}</small></td><td>${esc(t.origin)} → ${esc(t.destination)}</td>
  <td>${t.vehicle}<br><small>${esc(t.driver)}</small></td><td><b>${t.distance_km} km</b><br><small>${t.duration_min} min</small></td><td>${badge(t.status)}</td>
  <td>${["Scheduled", "In Progress"].includes(t.status) ? `<button class="btn ghost sm" data-c="${t.id}">✓ Complete</button>` : ""}</td></tr>`).join("") || '<tr><td colspan="6" class="empty">No trips yet. Schedule one above.</td></tr>'}</table></div></div>`;
  wireRows(el);
  el.querySelectorAll("[data-c]").forEach(b => b.onclick = async () => { await api(`/api/trips/${b.dataset.c}/complete`, "POST"); toast("Trip completed"); trips(el); });
  $("tf").onsubmit = async e => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    ["shipment_id", "vehicle_id", "driver_id"].forEach(k => f[k] = +f[k]);
    try { await api("/api/trips", "POST", f); toast("Trip scheduled"); trips(el); } catch (er) { toast(er.message, true); }
  };
}

/* ---------- route planner (optimise) ---------- */
async function planner(el) {
  const vehicles = await api("/api/vehicles");
  const ships = (await api("/api/shipments")).filter(s => !["Delivered", "Cancelled"].includes(s.status));
  el.innerHTML = `<h2>Route planner</h2><p class="sub">Pick a vehicle and optimise the order of its pickups and deliveries.</p>
  <div class="grid3"><div class="card"><div id="map" class="map tall"></div></div><div class="card"><h3>Optimise a vehicle</h3>
  <select id="pv">${opts(vehicles, v => `<option value="${v.id}">${v.reg_no} · ${v.type} (${v.status})</option>`)}</select>
  <button class="btn full" id="go">Optimize route</button><div id="res" style="margin-top:16px"></div></div></div>
  <h3 style="margin-top:24px">Compare route options</h3>
  <div class="grid3"><div class="card"><div id="cmap" class="map tall"></div></div><div class="card">
  <label style="margin-top:0">Shipment</label><select id="cs">${ships.map(s => `<option value="${s.id}">#${s.id} · ${esc(s.origin)} → ${esc(s.destination)}</option>`).join("")}</select>
  <div class="opts" id="copts" style="margin-top:12px"></div>
  <button class="btn full" id="copen" hidden>Open tracking to use a route</button></div></div>`;
  map = newMap("map"); let layer;
  const cmap = newMap("cmap"), clayer = L.layerGroup().addTo(cmap);
  const compare = async () => {
    const id = $("cs").value;
    if (!id) { $("copts").innerHTML = '<div class="empty">No open shipments. Create one first.</div>'; return; }
    try {
      const d = await api("/api/shipments/" + id);
      if ($("cs").value !== id) return;
      const show = key => {
        clayer.clearLayers();
        d.options.forEach(o => { const l = L.polyline(o.path, o.key === key ? { color: "#ff7a1a", weight: 6 } : { color: "#94a3b8", weight: 4, dashArray: "8 8" }).addTo(clayer).bindTooltip(o.name); if (o.key === key) { l.bringToFront(); } });
        $("copts").innerHTML = d.options.map(o => `<div class="opt ${o.key === key ? "on" : ""}" data-k="${o.key}" style="cursor:pointer"><b>${esc(o.name)}</b>${o.distance_km} km<br><small>${fmtMin(o.duration_min)} · ${o.fuel_l} L fuel</small></div>`).join("");
        $("copts").querySelectorAll("[data-k]").forEach(c => c.onclick = () => show(c.dataset.k));
      };
      show(d.options.some(o => o.key === d.route_choice) ? d.route_choice : d.options[0].key);
      cmap.fitBounds(d.options.flatMap(o => o.path), { padding: [30, 30] });
      $("copen").hidden = false; $("copen").onclick = () => openTrack(d.id);
    } catch (e) { toast(e.message, true); }
  };
  $("cs").onchange = compare; compare();
  $("go").onclick = async () => {
    try {
      const r = await api(`/api/vehicles/${$("pv").value}/optimize`);
      if (layer) layer.remove(); layer = L.layerGroup().addTo(map);
      const pts = [r.start, ...r.stops.map(s => [s.lat, s.lng])];
      L.polyline(pts, { color: "#e0364b", weight: 5 }).addTo(layer);
      r.stops.forEach((s, i) => L.marker([s.lat, s.lng]).addTo(layer).bindTooltip(`${i + 1}. ${s.type}: ${s.place}`));
      map.fitBounds(pts, { padding: [40, 40] });
      $("res").innerHTML = `<div class="stats"><div class="stat"><span>Total distance</span><b>${r.total_km} km</b></div><div class="stat"><span>Total time</span><b>${fmtMin(r.total_min)}</b></div>
      <div class="stat"><span>Before optimising</span><b>${r.unoptimised_km} km</b></div><div class="stat"><span>Distance saved</span><b>${r.saved_km} km</b></div></div>
      <div style="margin-top:12px">${r.stops.map((s, i) => `<div class="stop ${s.type[0]}"><i>${i + 1}</i><div><b>${s.type}</b> · #${s.shipment_id}<br><small>${esc(s.place)}</small></div></div>`).join("")}</div>`;
    } catch (e) { toast(e.message, true); }
  };
}

/* ---------- live GPS ---------- */
async function live(el) {
  el.innerHTML = `<h2>Live GPS tracking</h2><p class="sub"><span class="dot" id="wd"></span><span id="wt">Connecting...</span> Run <code>python simulate.py</code> to move vehicles.</p>
  <div class="grid3"><div class="card"><div id="map" class="map tall"></div></div><div class="card"><h3>Vehicles in transit</h3><div id="lst"></div></div></div>`;
  map = newMap("map"); const mk = {}, info = {}, rt = {}, here = map;
  const drawRoute = async id => {
    if (rt[id]) return;
    const g = rt[id] = L.layerGroup().addTo(here);
    try {
      const d = await api("/api/shipments/" + id);
      if (rt[id] !== g || map !== here) return;
      const o = d.options.find(x => x.key === d.route_choice) || d.options[0], p = o.path;
      L.polyline(p, { color: "#ff7a1a", weight: 5 }).addTo(g);
      L.circleMarker(p[0], { radius: 7, color: "#0e1a2b", fillColor: "#fff", fillOpacity: 1 }).addTo(g).bindTooltip("Pickup: " + d.origin);
      L.circleMarker(p[p.length - 1], { radius: 7, color: "#15a36b", fillOpacity: 1 }).addTo(g).bindTooltip("Delivery: " + d.destination);
      const all = Object.values(rt).flatMap(x => x.getLayers()).filter(l => l.getLatLngs).flatMap(l => l.getLatLngs());
      here.fitBounds(L.latLngBounds(all), { padding: [30, 30] });
    } catch { g.remove(); delete rt[id]; }
  };
  const upd = s => {
    info[s.id] = s; const ll = [s.lat, s.lng];
    if (!["In Transit", "Delayed"].includes(s.status)) { if (mk[s.id]) { mk[s.id].remove(); delete mk[s.id]; } if (rt[s.id]) { rt[s.id].remove(); delete rt[s.id]; } delete info[s.id]; }
    else if (mk[s.id]) mk[s.id].setLatLng(ll);
    else mk[s.id] = L.marker(ll, { icon: truckIcon() }).addTo(map).on("click", () => openTrack(s.id));
    $("lst").innerHTML = Object.values(info).map(i => `<div class="stop" style="cursor:pointer" onclick="openTrack(${i.id})"><div style="flex:1"><b>#${i.id} · ${esc(i.vehicle)}</b><br><small>${esc(i.origin)} → ${esc(i.destination)}</small>
      <div class="bar" style="margin-top:6px"><i style="width:${i.progress}%"></i></div></div><b>${Math.round(i.progress)}%</b></div>`).join("") || '<div class="empty">No vehicles moving. Start a shipment first.</div>';
  };
  (await api("/api/shipments?status=In%20Transit,Delayed")).forEach(upd); Object.keys(info).forEach(drawRoute); if (!Object.keys(info).length) upd({ id: 0, status: "x" });
  sock = new WebSocket(wsUrl(0));
  sock.onopen = () => { $("wd").classList.add("on"); $("wt").textContent = "WebSocket connected · simulated GPS. "; };
  sock.onclose = () => { if ($("wd")) { $("wd").classList.remove("on"); $("wt").textContent = "Disconnected. "; } };
  sock.onmessage = e => { const s = JSON.parse(e.data); upd(s); if (info[s.id]) drawRoute(s.id); };
}

/* ---------- fleet / drivers / users ---------- */
async function fleet(el) {
  const v = await api("/api/vehicles");
  el.innerHTML = `<h2>Fleet management</h2><p class="sub">Registered vehicles and their current status.</p><div class="grid3"><div class="card"><h3>Vehicles</h3><div class="tbl"><table>
  <tr><th>Reg no</th><th>Type</th><th>Capacity</th><th>Status</th></tr>${v.map(x => `<tr><td><b>${x.reg_no}</b></td><td>${x.type}</td><td>${x.capacity_kg} kg</td><td>${badge(x.status)}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>Register a vehicle</h3><form id="vf"><label>Registration number</label><input name="reg_no" required placeholder="TRK-110"><label>Type</label>
  <select name="type"><option>Truck</option><option>Van</option><option>Mini Bus</option><option>Car</option></select><label>Capacity (kg)</label><input name="capacity_kg" type="number" min="1" required>
  <button class="btn full">Register vehicle</button></form></div></div>`;
  $("vf").onsubmit = async e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); f.capacity_kg = +f.capacity_kg;
    try { await api("/api/vehicles", "POST", f); toast("Vehicle registered"); fleet(el); } catch (er) { toast(er.message, true); } };
}
async function drivers(el) {
  const d = await api("/api/drivers");
  el.innerHTML = `<h2>Driver management</h2><p class="sub">Drivers available for trips.</p><div class="grid3"><div class="card"><h3>Drivers</h3><div class="tbl"><table>
  <tr><th>Name</th><th>Phone</th><th>Licence</th><th>Status</th></tr>${d.map(x => `<tr><td><b>${esc(x.name)}</b></td><td>${esc(x.phone)}</td><td>${esc(x.license_no)}</td><td>${badge(x.status)}</td></tr>`).join("")}</table></div></div>
  ${["admin", "manager"].includes(user.role) ? `<div class="card"><h3>Add a driver</h3><form id="df"><label>Name</label><input name="name" required><label>Phone</label><input name="phone" required><label>Licence number</label><input name="license_no" required>
  <button class="btn full">Add driver</button></form></div>` : ""}</div>`;
  if ($("df")) $("df").onsubmit = async e => { e.preventDefault();
    try { await api("/api/drivers", "POST", Object.fromEntries(new FormData(e.target))); toast("Driver added"); drivers(el); } catch (er) { toast(er.message, true); } };
}
async function users(el) {
  const u = await api("/api/users");
  el.innerHTML = `<h2>User management</h2><p class="sub">Admin only. Roles decide what each person can change.</p><div class="grid3"><div class="card"><h3>Users</h3><div class="tbl"><table>
  <tr><th>Name</th><th>Username</th><th>Role</th></tr>${u.map(x => `<tr><td><b>${esc(x.full_name)}</b></td><td>${esc(x.username)}</td><td>${badge(x.role)}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h3>Add a user</h3><form id="uf"><label>Full name</label><input name="full_name" required><label>Username</label><input name="username" required><label>Password</label><input name="password" type="password" required>
  <label>Role</label><select name="role"><option>dispatcher</option><option>manager</option><option>admin</option></select><button class="btn full">Add user</button></form></div></div>`;
  $("uf").onsubmit = async e => { e.preventDefault();
    try { await api("/api/users", "POST", Object.fromEntries(new FormData(e.target))); toast("User added"); users(el); } catch (er) { toast(er.message, true); } };
}
boot();
