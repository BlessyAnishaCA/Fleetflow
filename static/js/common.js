const tok = () => localStorage.getItem("ff_token");
async function api(path, method = "GET", body) {
  const r = await fetch(path, {
    method, body: body ? JSON.stringify(body) : undefined,
    headers: { "Content-Type": "application/json", ...(tok() ? { Authorization: "Bearer " + tok() } : {}) },
  });
  if (r.status === 401) { localStorage.removeItem("ff_token"); location.href = "/"; throw new Error("Please log in"); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Please check the form and try again");
  return d;
}
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtDT = s => s ? new Date(s).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "-";
const fmtMin = m => `${Math.floor(m / 60)} hr ${Math.round(m % 60)} min`;
const badge = s => `<span class="badge b-${String(s).toLowerCase().replace(/\s+/g, "-")}">${esc(s)}</span>`;
const wsUrl = id => (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/tracking/" + id;
const truckIcon = () => L.divIcon({ className: "truck-marker", html: "🚚", iconSize: [34, 34], iconAnchor: [17, 17] });
function toast(msg, err) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 3200);
}
function newMap(id) {
  const m = L.map(id).setView([17.5, 78.5], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap contributors", referrerPolicy: "strict-origin-when-cross-origin" }).addTo(m);
  return m;
}
const toLocalInput = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

const ROLE_LABEL = { admin: "Administrator", manager: "Fleet Manager", dispatcher: "Dispatcher", driver: "Driver" };
