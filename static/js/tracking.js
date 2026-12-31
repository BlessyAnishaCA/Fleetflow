const sid = location.pathname.split("/").pop();
let ME, S, map, lines = {}, vehicle, route = "shortest", traffic = "normal", sock;
if (!tok()) location.href = "/";
const $ = id => document.getElementById(id);

async function load() {
  S = await api("/api/shipments/" + sid); if (!ME) ME = await api("/api/me"); route = S.options.some(o => o.key === S.route_choice) ? S.route_choice : "shortest"; traffic = S.traffic; render(); drawMap(); connect();
}
function opt() { return S.options.find(o => o.key === route); }
function minutes() { return opt().duration_min * (1 + S.traffic_table[traffic].extra * (opt().traffic_sensitivity ?? 1)); }
function departure() { return $("dep") ? $("dep").value : toLocalInput(new Date(S.pickup_time)); }

function render() {
  const o = opt();
  $("root").innerHTML = `<div class="thead"><div><a href="/" style="color:var(--mute);text-decoration:none">← FleetFlow</a><h2>Shipment tracking · #${S.id}</h2>
    <div class="sub" style="margin:2px 0 0">${esc(S.customer)} → ${esc(S.receiver)} ${badge(S.status)}</div></div>
    <div><button class="btn ghost" id="st" ${NEXTBTN() ? "" : "hidden"}>${NEXTBTN()}</button> <button class="btn" onclick="window.close()">Close tracking</button></div></div>
  <div class="tcols"><div class="stack">
   <div class="card"><div class="stats"><div class="stat"><span>Pickup</span><b>${esc(S.origin)}</b></div><div class="stat"><span>Delivery</span><b>${esc(S.destination)}</b></div>
    <div class="stat"><span>Vehicle</span><b>${esc(S.vehicle || "Not assigned")}</b></div><div class="stat"><span>Driver</span><b>${esc(S.driver || "Not assigned")}</b></div>
    <div class="stat"><span>Current status</span><b>${esc(S.status)}</b></div><div class="stat"><span>Estimated delivery</span><b id="eta">${fmtDT(S.eta)}</b></div></div></div>
   <div class="card"><h3>Traffic-aware route planning</h3><label style="margin-top:0">Select traffic condition</label>
    <select id="tr">${Object.entries(S.traffic_table).map(([k, v]) => `<option value="${k}" ${k === traffic ? "selected" : ""}>${v.label}</option>`).join("")}</select>
    <small style="color:var(--mute)" id="trn"></small>
    <h3 style="margin-top:20px">Available route options</h3><div class="opts">${S.options.map(x => `<div class="opt ${x.key === route ? "on" : ""}" data-k="${x.key}"><b>${x.name}</b>${x.distance_km} km<br><small>Estimated time: ${fmtMin(x.duration_min)}</small><br><small>Est. fuel: ${x.fuel_l} L</small>${x.key === route ? "<br><small><b>Selected</b></small>" : ""}</div>`).join("")}</div>
    <div class="stats" style="margin-top:12px"><div class="stat"><span>Selected route distance</span><b>${o.distance_km} km</b></div><div class="stat"><span>Estimated travel time</span><b id="tt"></b></div></div></div>
   <div class="card"><h3>Estimated delivery calculation</h3><label style="margin-top:0">Departure time</label><input type="datetime-local" id="dep" value="${toLocalInput(new Date(S.pickup_time))}">
    <div class="stat" style="margin-top:12px"><span>Calculated estimated delivery</span><b id="calc"></b></div><button class="btn full" id="save">Calculate &amp; save ETA</button><button class="btn ghost full" id="recalc" style="margin-top:8px">↻ Recalculate best route now</button>
    <p style="color:var(--mute);font-size:12px">ETA uses the selected route and a simulated traffic condition. It is an estimate, not live traffic.</p></div></div>
   <div class="stack sticky"><div class="card"><h3><span class="dot" id="wd"></span><span id="wt">Connecting to live GPS...</span></h3>
    <div style="display:flex;justify-content:space-between"><small>Vehicle route progress</small><b id="pp"></b></div><div class="bar"><i id="pb"></i></div>
    <p style="color:var(--mute);font-size:12px" id="hint"></p><div id="map" class="map tall" style="margin-top:8px"></div></div><div class="card"><h3>Shipment history</h3><div id="hist"></div></div></div></div>`;
  $("tr").onchange = e => { traffic = e.target.value; refreshCalc(); };
  document.querySelectorAll(".opt").forEach(c => c.onclick = () => { route = c.dataset.k; render(); drawMap(); });
  $("dep").onchange = refreshCalc;
  $("save").onclick = async () => {
    try { S = { ...S, ...await api(`/api/shipments/${sid}/eta`, "POST", { route, traffic, departure: $("dep").value }) }; $("eta").textContent = fmtDT(S.eta); toast("ETA saved"); } catch (e) { toast(e.message, true); }
  };
  if ($("st") && NEXTBTN()) $("st").onclick = async () => { try { await api(`/api/shipments/${sid}/status`, "POST", { status: NEXTSTATUS() }); await load(); } catch (e) { toast(e.message, true); } };
  refreshCalc(); setProgress(S.progress);
  $("recalc").onclick = async () => { try { const r = await api(`/api/shipments/${sid}/recalculate`, "POST"); toast(`Route recalculated: ${r.route} · new ETA saved`); await load(); } catch (e) { toast(e.message, true); } };
  if (ME.role === "driver") { ["save", "recalc", "dep", "tr"].forEach(i => { $(i).disabled = true; $(i).hidden = i === "save" || i === "recalc"; }); document.querySelectorAll(".opt").forEach(c => { c.onclick = null; c.style.cursor = "default"; }); }
  if (ME.role === "admin") ["st", "save", "recalc"].forEach(i => { if ($(i)) $(i).hidden = true; });
  loadHistory();
}
const NEXTSTATUS = () => ({ Assigned: "In Transit", "In Transit": "Delivered", Delayed: "Delivered" }[S.status]);
const NEXTBTN = () => ({ Assigned: "▶ Start shipment", "In Transit": "✓ Mark delivered", Delayed: "✓ Mark delivered" }[S.status] || "");
function refreshCalc() {
  const ex = S.traffic_table[traffic].extra, m = minutes();
  $("trn").textContent = `Traffic simulation: ${S.traffic_table[traffic].label} (${Math.round(ex * 100)}% additional estimated travel time)`;
  $("tt").textContent = fmtMin(m);
  $("calc").textContent = fmtDT(new Date(new Date($("dep").value).getTime() + m * 60000));
}
function setProgress(p) {
  p = p || 0; $("pp").textContent = Math.round(p) + "%"; $("pb").style.width = p + "%";
  $("hint").textContent = ["In Transit", "Delayed"].includes(S.status) ? "Receiving simulated vehicle location updates." :
    S.status === "Delivered" ? "Delivered. The journey is complete." : "Start the shipment, then run python simulate.py to see the vehicle move.";
}
async function loadHistory() {
  try {
    const h = await api(`/api/shipments/${sid}/history`);
    $("hist").innerHTML = h.map(x => `<div class="stop"><div><b>${esc(x.kind === "route" ? "Route / traffic" : x.note === "Shipment created" ? "Created" : x.status)}</b><br><small>${esc(x.note)} · ${fmtDT(x.created_at)}</small></div></div>`).join("") || "<small>No history yet</small>";
  } catch { }
}
function drawMap() {
  if (map) map.remove(); map = newMap("map"); lines = {};
  S.options.forEach(x => lines[x.key] = L.polyline(x.path, x.key === route ? { color: "#ff7a1a", weight: 6 } : { color: "#94a3b8", weight: 4, dashArray: "8 8" }).addTo(map));
  const p = opt().path;
  L.circleMarker(p[0], { radius: 8, color: "#0e1a2b", fillColor: "#fff", fillOpacity: 1 }).addTo(map).bindTooltip("Pickup: " + S.origin);
  L.circleMarker(p[p.length - 1], { radius: 8, color: "#15a36b", fillColor: "#15a36b", fillOpacity: 1 }).addTo(map).bindTooltip("Delivery: " + S.destination);
  map.fitBounds(lines[route].getBounds(), { padding: [30, 30] });
  if (S.lat && S.status !== "Created") vehicle = L.marker([S.lat, S.lng], { icon: truckIcon() }).addTo(map);
}
function connect() {
  if (sock) sock.close();
  sock = new WebSocket(wsUrl(sid));
  sock.onopen = () => { $("wd").classList.add("on"); $("wt").textContent = "WebSocket connected · simulated GPS"; };
  sock.onclose = () => { if ($("wd")) { $("wd").classList.remove("on"); $("wt").textContent = "Live GPS disconnected"; } };
  sock.onmessage = e => {
    const m = JSON.parse(e.data); const changed = m.status !== S.status; S = { ...S, ...m };
    if (changed) { load(); return; }
    if (vehicle) vehicle.setLatLng([m.lat, m.lng]); else vehicle = L.marker([m.lat, m.lng], { icon: truckIcon() }).addTo(map);
    setProgress(m.progress);
  };
}
load().catch(e => $("root").innerHTML = `<div class="empty">${esc(e.message)}</div>`);
