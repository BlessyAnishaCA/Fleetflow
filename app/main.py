"""FleetFlow API - Milestones 1 & 2
Auth + roles, shipments, vehicles, drivers, trip scheduling, route options,
traffic-aware ETA, route optimisation and live GPS over WebSockets."""
import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, geo

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKENS: dict = {}
TRAFFIC = geo.TRAFFIC


# ---------------------------------------------------------------- startup
def seed():
    # demo logins are re-created on every start, so login always works
    for u, p, n, r in [("admin", "admin123", "FleetFlow System Admin", "admin"),
                       ("manager", "manager123", "Meera Manager", "manager"),
                       ("dispatcher", "dispatcher123", "Dev Dispatcher", "dispatcher")]:
        if not db.query("SELECT id FROM users WHERE username=?", (u,), one=True):
            db.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,?)",
                       (u, db.hash_pw(p), n, r))
    if db.query("SELECT id FROM vehicles LIMIT 1"):
        return
    for reg, t, cap in [("TRK-101", "Truck", 9000), ("TRK-106", "Truck", 12000), ("VAN-202", "Van", 1800),
                        ("VAN-207", "Van", 2000), ("BUS-303", "Mini Bus", 3000), ("CAR-404", "Car", 500)]:
        db.execute("INSERT INTO vehicles(reg_no,type,capacity_kg) VALUES(?,?,?)", (reg, t, cap))
    for n, ph, lic in [("Rajesh Kumar", "9840011111", "TN-2019-4471"), ("Suresh Gowda", "9840022222", "KA-2018-1290"),
                       ("Anita Sharma", "9840033333", "MH-2020-7782"), ("Imran Khan", "9840044444", "KL-2017-3351")]:
        db.execute("INSERT INTO drivers(name,phone,license_no) VALUES(?,?,?)", (n, ph, lic))
    now = datetime.now().replace(minute=0, second=0, microsecond=0)
    demo = [("ABC Company", "XYZ Stores", "Kochi, Kerala", "Thiruvananthapuram, Kerala", 1, 1),
            ("Bluedart", "ABC Stores", "Kochi, Kerala", "Nashik, Maharashtra", 1, 1),
            ("pqr Company", "abc Stores", "Kollam, Kerala", "Chennai, Tamil Nadu", 3, 2),
            ("mno company", "qwe shop", "Kolkata, West Bengal", "Chennai, Tamil Nadu", 2, 3),
            ("Tata Steel", "Metro Mart", "Bengaluru, Karnataka", "Mysuru, Karnataka", None, None),
            ("Reliance Retail", "City Mall", "Pune, Maharashtra", "Mumbai, Maharashtra", None, None)]
    for i, (c, r, o, d, v, dr) in enumerate(demo):
        pickup = (now + timedelta(hours=i + 1)).isoformat()
        sid = db.execute(
            "INSERT INTO shipments(customer,receiver,origin,destination,vehicle_id,driver_id,status,pickup_time,created_at,lat,lng)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (c, r, o, d, v, dr, "Assigned" if v else "Created", pickup, datetime.now().isoformat(), *geo.coords(o)))
        recalc_eta(sid)
    # make one shipment already moving so the dashboard has something live
    set_status(3, "In Transit")
    apply_progress(3, 35)


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    m3.init()
    m5.init()
    seed()
    m3.seed()
    m5.seed()
    task = None if os.getenv("FLEETFLOW_USE_CELERY") else asyncio.create_task(m3.scheduler())
    yield
    if task:
        task.cancel()


app = FastAPI(title="FleetFlow API", version="2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")


# ---------------------------------------------------------------- auth
def current_user(authorization: Optional[str] = Header(None)):
    user = TOKENS.get((authorization or "").replace("Bearer ", ""))
    if not user or user.get("exp", 1e18) < time.time():
        raise HTTPException(401, "Please log in again")
    return user


def roles(*allowed):
    def dep(user=Depends(current_user)):
        if user["role"] not in allowed:
            raise HTTPException(403, "Your role cannot do this")
        return user
    return dep


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn):
    u = db.query("SELECT * FROM users WHERE lower(username)=?", (body.username.strip().lower(),), one=True)
    if not u or not db.verify_pw(body.password, u["password_hash"]):
        raise HTTPException(401, "Wrong username or password")
    token = secrets.token_hex(16)
    TOKENS[token] = {"id": u["id"], "username": u["username"], "role": u["role"], "full_name": u["full_name"],
                      "exp": time.time() + 12 * 3600}          # sessions last 12 hours
    return {"token": token, "user": TOKENS[token]}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return user


@app.get("/api/meta")
def meta(user=Depends(current_user)):
    return {"locations": geo.location_names(), "traffic": TRAFFIC}


# ---------------------------------------------------------------- shipments
def ship_full(sid: int):
    s = db.query("""SELECT s.*, v.reg_no AS vehicle, d.name AS driver FROM shipments s
                    LEFT JOIN vehicles v ON v.id=s.vehicle_id LEFT JOIN drivers d ON d.id=s.driver_id
                    WHERE s.id=?""", (sid,), one=True)
    if not s:
        raise HTTPException(404, "Shipment not found")
    return s


def chosen_route(s):
    opts = geo.route_options(s["origin"], s["destination"])
    return next((o for o in opts if o["key"] == s["route_choice"]), opts[0]), opts


def recalc_eta(sid, route=None, traffic=None, departure=None):
    s = ship_full(sid)
    route, traffic = route or s["route_choice"], traffic or s["traffic"]
    departure = departure or s["pickup_time"]
    opts = geo.route_options(s["origin"], s["destination"])
    opt = next((o for o in opts if o["key"] == route), opts[0])
    minutes = opt["duration_min"] * (1 + TRAFFIC[traffic]["extra"] * opt.get("traffic_sensitivity", 1))
    eta = (datetime.fromisoformat(departure) + timedelta(minutes=minutes)).isoformat()
    db.execute("UPDATE shipments SET route_choice=?, traffic=?, pickup_time=?, eta=? WHERE id=?",
               (route, traffic, departure, eta, sid))


def apply_progress(sid, progress):
    s = ship_full(sid)
    route, _ = chosen_route(s)
    lat, lng = geo.position_at(route["path"], progress)
    db.execute("UPDATE shipments SET progress=?, lat=?, lng=? WHERE id=?", (progress, lat, lng, sid))
    if s["vehicle_id"]:
        db.execute("UPDATE vehicles SET lat=?, lng=? WHERE id=?", (lat, lng, s["vehicle_id"]))


def set_status(sid, status):
    s = ship_full(sid)
    if status == "In Transit" and s["status"] == "Delayed":          # delayed shipment resumes
        db.execute("UPDATE shipments SET status='In Transit' WHERE id=?", (sid,))
    elif status == "In Transit":
        if not s["vehicle_id"]:
            raise HTTPException(400, "Assign a vehicle (Trip Scheduling) before starting this shipment")
        db.execute("UPDATE shipments SET status='In Transit', progress=0 WHERE id=?", (sid,))
        db.execute("UPDATE vehicles SET status='On Trip' WHERE id=?", (s["vehicle_id"],))
        db.execute("UPDATE trips SET status='In Progress' WHERE shipment_id=? AND status='Scheduled'", (sid,))
        apply_progress(sid, 0)
    elif status == "Delayed":
        if s["status"] != "In Transit":
            raise HTTPException(400, "Only an In Transit shipment can be marked Delayed")
        db.execute("UPDATE shipments SET status='Delayed' WHERE id=?", (sid,))
    elif status in ("Delivered", "Cancelled"):
        if status == "Delivered":
            apply_progress(sid, 100)
        db.execute("UPDATE shipments SET status=? WHERE id=?", (status, sid))
        if s["vehicle_id"]:
            db.execute("UPDATE vehicles SET status='Available' WHERE id=?", (s["vehicle_id"],))
        db.execute("UPDATE trips SET status=? WHERE shipment_id=? AND status IN ('Scheduled','In Progress')",
                   ("Completed" if status == "Delivered" else "Cancelled", sid))
    else:
        raise HTTPException(400, "Unknown status")


class ShipmentIn(BaseModel):
    customer: str
    receiver: str
    origin: str
    destination: str
    vehicle_id: Optional[int] = None
    pickup_time: str


@app.get("/api/shipments")
def list_shipments(status: Optional[str] = None, user=Depends(current_user)):
    sql = """SELECT s.*, v.reg_no AS vehicle, d.name AS driver FROM shipments s
             LEFT JOIN vehicles v ON v.id=s.vehicle_id LEFT JOIN drivers d ON d.id=s.driver_id"""
    args = ()
    if status:
        names = [x.strip() for x in status.split(",")]
        sql, args = sql + " WHERE s.status IN (%s)" % ",".join("?" * len(names)), tuple(names)
    return db.query(sql + " ORDER BY s.id DESC", args)


@app.post("/api/shipments")
def create_shipment(body: ShipmentIn, user=Depends(roles("admin", "manager", "dispatcher"))):
    try:
        lat, lng = geo.coords(body.origin)
        geo.coords(body.destination)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.origin == body.destination:
        raise HTTPException(400, "Origin and destination must be different")
    status = "Assigned" if body.vehicle_id else "Created"
    sid = db.execute(
        "INSERT INTO shipments(customer,receiver,origin,destination,vehicle_id,status,pickup_time,created_at,lat,lng)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (body.customer, body.receiver, body.origin, body.destination, body.vehicle_id, status,
         body.pickup_time, datetime.now().isoformat(), lat, lng))
    recalc_eta(sid)
    return ship_full(sid)


@app.get("/api/shipments/{sid}")
def shipment_detail(sid: int, user=Depends(current_user)):
    m5.enforce_driver_owns(user, sid)
    s = ship_full(sid)
    route, opts = chosen_route(s)
    s["options"] = opts
    s["traffic_table"] = TRAFFIC
    return s


class StatusIn(BaseModel):
    status: str


@app.post("/api/shipments/{sid}/status")
async def change_status(sid: int, body: StatusIn, user=Depends(current_user)):
    m5.enforce_driver_status(user, sid, body.status)
    set_status(sid, body.status)
    await broadcast(sid)
    return ship_full(sid)


class EtaIn(BaseModel):
    route: str
    traffic: str
    departure: str


@app.post("/api/shipments/{sid}/eta")
def save_eta(sid: int, body: EtaIn, user=Depends(current_user)):
    if body.traffic not in TRAFFIC or body.route not in ("shortest", "fastest", "avoid", "fuel"):
        raise HTTPException(400, "Invalid route or traffic option")
    recalc_eta(sid, body.route, body.traffic, body.departure)
    return ship_full(sid)


class LocationIn(BaseModel):
    progress: float


@app.post("/api/shipments/{sid}/location")
async def update_location(sid: int, body: LocationIn, user=Depends(current_user)):
    s = ship_full(sid)
    if s["status"] not in ("In Transit", "Delayed"):
        raise HTTPException(400, "Shipment is not In Transit")
    apply_progress(sid, min(100.0, body.progress))
    if body.progress >= 100:
        set_status(sid, "Delivered")
    await broadcast(sid)
    return ship_full(sid)


# ---------------------------------------------------------------- vehicles / drivers / users
class VehicleIn(BaseModel):
    reg_no: str
    type: str
    capacity_kg: int


@app.get("/api/vehicles")
def vehicles(user=Depends(current_user)):
    return db.query("SELECT * FROM vehicles ORDER BY id")


@app.post("/api/vehicles")
def add_vehicle(body: VehicleIn, user=Depends(roles("admin", "manager"))):
    if db.query("SELECT id FROM vehicles WHERE reg_no=?", (body.reg_no,), one=True):
        raise HTTPException(400, "That registration number already exists")
    vid = db.execute("INSERT INTO vehicles(reg_no,type,capacity_kg) VALUES(?,?,?)",
                     (body.reg_no.upper(), body.type, body.capacity_kg))
    return db.query("SELECT * FROM vehicles WHERE id=?", (vid,), one=True)


class DriverIn(BaseModel):
    name: str
    phone: str
    license_no: str


@app.get("/api/drivers")
def drivers(user=Depends(current_user)):
    return db.query("SELECT * FROM drivers ORDER BY id")


@app.post("/api/drivers")
def add_driver(body: DriverIn, user=Depends(roles("admin", "manager"))):
    did = db.execute("INSERT INTO drivers(name,phone,license_no) VALUES(?,?,?)",
                     (body.name, body.phone, body.license_no))
    return db.query("SELECT * FROM drivers WHERE id=?", (did,), one=True)


class UserIn(BaseModel):
    username: str
    password: str
    full_name: str
    role: str
    driver_id: Optional[int] = None
    email: str = ""
    phone: str = ""


@app.get("/api/users")
def users(user=Depends(roles("admin"))):
    return db.query("""SELECT u.id,u.username,u.full_name,u.role,p.email,p.phone,p.driver_id FROM users u
                       LEFT JOIN user_profiles p ON p.user_id=u.id ORDER BY u.id""")


@app.post("/api/users")
def add_user(body: UserIn, user=Depends(roles("admin"))):
    return m5.create_account(body)


# ---------------------------------------------------------------- trips
class TripIn(BaseModel):
    shipment_id: int
    vehicle_id: int
    driver_id: int
    start_time: str
    end_time: str


def trip_rows(where="", args=()):
    rows = db.query(f"""SELECT t.*, s.origin, s.destination, v.reg_no AS vehicle, d.name AS driver
                        FROM trips t JOIN shipments s ON s.id=t.shipment_id
                        LEFT JOIN vehicles v ON v.id=t.vehicle_id LEFT JOIN drivers d ON d.id=t.driver_id
                        {where} ORDER BY t.id DESC""", args)
    for r in rows:
        opt = geo.route_options(r["origin"], r["destination"])[0]
        r["distance_km"], r["duration_min"] = opt["distance_km"], opt["duration_min"]
    return rows


@app.get("/api/trips")
def trips(user=Depends(current_user)):
    return trip_rows()


@app.post("/api/trips")
def schedule_trip(body: TripIn, user=Depends(roles("admin", "manager", "dispatcher"))):
    s = ship_full(body.shipment_id)
    if s["status"] != "Created":
        raise HTTPException(400, "That shipment is already assigned")
    if body.end_time <= body.start_time:
        raise HTTPException(400, "End time must be after start time")
    tid = db.execute("INSERT INTO trips(code,shipment_id,vehicle_id,driver_id,start_time,end_time) VALUES('',?,?,?,?,?)",
                     (body.shipment_id, body.vehicle_id, body.driver_id, body.start_time, body.end_time))
    db.execute("UPDATE trips SET code=? WHERE id=?", (f"TRP-{datetime.now().year}-{100 + tid}", tid))
    db.execute("UPDATE shipments SET vehicle_id=?, driver_id=?, status='Assigned', pickup_time=? WHERE id=?",
               (body.vehicle_id, body.driver_id, body.start_time, body.shipment_id))
    recalc_eta(body.shipment_id)
    return trip_rows("WHERE t.id=?", (tid,))[0]


@app.post("/api/trips/{tid}/complete")
async def complete_trip(tid: int, user=Depends(current_user)):
    t = db.query("SELECT * FROM trips WHERE id=?", (tid,), one=True)
    if not t:
        raise HTTPException(404, "Trip not found")
    set_status(t["shipment_id"], "Delivered")
    await broadcast(t["shipment_id"])
    return {"ok": True}


@app.get("/api/availability")
def availability(user=Depends(current_user)):
    return {
        "shipments": db.query("SELECT id,customer,origin,destination FROM shipments WHERE status='Created'"),
        "vehicles": db.query("SELECT id,reg_no,type FROM vehicles WHERE status='Available'"),
        "drivers": db.query("SELECT id,name FROM drivers WHERE status='Available'"),
        "total_trips": db.query("SELECT COUNT(*) AS n FROM trips", one=True)["n"],
    }


@app.get("/api/dashboard")
def dashboard(user=Depends(current_user)):
    n = lambda sql: db.query(sql, one=True)["n"]
    return {
        "shipments": n("SELECT COUNT(*) AS n FROM shipments"),
        "in_transit": n("SELECT COUNT(*) AS n FROM shipments WHERE status IN ('In Transit','Delayed')"),
        "delivered": n("SELECT COUNT(*) AS n FROM shipments WHERE status='Delivered'"),
        "vehicles_free": n("SELECT COUNT(*) AS n FROM vehicles WHERE status='Available'"),
        "vehicles": n("SELECT COUNT(*) AS n FROM vehicles"),
        "drivers": n("SELECT COUNT(*) AS n FROM drivers"),
    }


# ---------------------------------------------------------------- route optimisation
@app.get("/api/vehicles/{vid}/optimize")
def optimize(vid: int, user=Depends(current_user)):
    """Greedy nearest-stop ordering (a delivery only after its pickup)."""
    v = db.query("SELECT * FROM vehicles WHERE id=?", (vid,), one=True)
    ships = db.query("SELECT * FROM shipments WHERE vehicle_id=? AND status IN ('Assigned','In Transit','Delayed')", (vid,))
    if not v or not ships:
        raise HTTPException(404, "This vehicle has no active shipments to optimise")
    pending = []
    for s in ships:
        if s["status"] == "Assigned":
            pending.append(("Pickup", s, s["origin"]))
        pending.append(("Delivery", s, s["destination"]))
    picked = {s["id"] for s in ships if s["status"] != "Assigned"}
    naive = [(k, s, n) for (k, s, n) in pending]
    cur = (v["lat"], v["lng"]) if v["lat"] else geo.coords(ships[0]["origin"])
    start = cur
    order, total_km = [], 0.0

    def km(a, b):
        return geo.haversine(a, b) * 1.18

    naive_km, p = 0.0, start
    for (_, _, n) in naive:
        naive_km += km(p, geo.coords(n))
        p = geo.coords(n)
    while pending:
        ok = [x for x in pending if x[0] == "Pickup" or x[1]["id"] in picked]
        nxt = min(ok, key=lambda x: geo.haversine(cur, geo.coords(x[2])))
        pending.remove(nxt)
        pos = geo.coords(nxt[2])
        total_km += km(cur, pos)
        if nxt[0] == "Pickup":
            picked.add(nxt[1]["id"])
        order.append({"type": nxt[0], "shipment_id": nxt[1]["id"], "place": nxt[2], "lat": pos[0], "lng": pos[1],
                      "customer": nxt[1]["customer"]})
        cur = pos
    return {"vehicle": v["reg_no"], "start": list(start), "stops": order,
            "total_km": round(total_km, 1), "total_min": round(total_km / 80 * 60),
            "unoptimised_km": round(naive_km, 1), "saved_km": round(max(0, naive_km - total_km), 1)}


# ---------------------------------------------------------------- websockets
class Hub:
    def __init__(self):
        self.conns: dict = {}

    async def add(self, key, ws):
        await ws.accept()
        self.conns.setdefault(key, set()).add(ws)

    def drop(self, key, ws):
        self.conns.get(key, set()).discard(ws)

    async def send(self, key, data):
        for ws in list(self.conns.get(key, ())):
            try:
                await ws.send_json(data)
            except Exception:
                self.drop(key, ws)


hub = Hub()


async def broadcast(sid):
    s = ship_full(sid)
    msg = {k: s[k] for k in ("id", "status", "progress", "lat", "lng", "eta", "vehicle", "origin", "destination", "customer")}
    await hub.send(sid, msg)
    await hub.send(0, msg)


@app.websocket("/ws/tracking/{sid}")
async def ws_tracking(ws: WebSocket, sid: int):
    await hub.add(sid, ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.drop(sid, ws)


# ---------------------------------------------------------------- pages
@app.get("/")
def home():
    return FileResponse(os.path.join(BASE, "static", "index.html"))


@app.get("/track/{sid}")
def track_page(sid: int):
    return FileResponse(os.path.join(BASE, "static", "tracking.html"))


# ---------------------------------------------------------------- Milestone 3 (kept in its own files)
from . import m3  # noqa: E402

app.include_router(m3.router)

from . import m4  # noqa: E402

m4.install(app)

from . import m5  # noqa: E402

m5.install(app)
