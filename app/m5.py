"""Final milestone: the remaining requirements - four roles with a driver portal, profile / settings / passwords,
Delayed status + route recalculation, shipment history, notifications, inspections, fleet details,
extra analytics, and PDF / Excel export."""
import asyncio
import io
import json
import time
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import db, geo, jobs, m3, notify, rbac
from .main import TOKENS, broadcast, current_user, roles

router = APIRouter()
ROLES = ("admin", "manager", "dispatcher", "driver")
NOW = "strftime('%Y-%m-%dT%H:%M:%S','now','localtime')"
CHECKS = {"brakes": "Brakes", "tires": "Tires", "lights": "Lights", "engine_oil": "Engine oil", "fluids": "Fluids / coolant",
          "steering": "Steering", "wipers_horn": "Wipers and horn", "body": "Body and mirrors"}
FAIL_TO_SERVICE = {"brakes": "Brake Service", "tires": "Tire Replacement", "engine_oil": "Oil Change", "fluids": "Engine Service"}

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS user_profiles(user_id INTEGER PRIMARY KEY, driver_id INTEGER, email TEXT DEFAULT '', phone TEXT DEFAULT '', notify_email INTEGER DEFAULT 1, notify_sms INTEGER DEFAULT 0, notify_push INTEGER DEFAULT 1)",
    "CREATE TABLE IF NOT EXISTS vehicle_meta(vehicle_id INTEGER PRIMARY KEY, fuel_type TEXT DEFAULT 'Diesel')",
    "CREATE TABLE IF NOT EXISTS shipment_history(id INTEGER PRIMARY KEY AUTOINCREMENT, shipment_id INTEGER, status TEXT, kind TEXT, note TEXT, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, ref_id INTEGER, message TEXT, processed INTEGER DEFAULT 0, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, subject TEXT, body TEXT, channels TEXT, event_id INTEGER, is_read INTEGER DEFAULT 0, created_at TEXT)",
    "CREATE TABLE IF NOT EXISTS inspections(id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER, driver_id INTEGER, inspector TEXT, insp_date TEXT, odometer_km INTEGER, checks TEXT, result TEXT, notes TEXT, created_at TEXT)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_notif ON notifications(event_id, user_id)",
    "CREATE INDEX IF NOT EXISTS idx_events_todo ON events(processed)",
    "CREATE INDEX IF NOT EXISTS idx_hist_ship ON shipment_history(shipment_id)",
    "CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read)",
    # triggers: every status / route / assignment / alert change is recorded automatically, wherever it happens
    f"""CREATE TRIGGER IF NOT EXISTS trg_ship_new AFTER INSERT ON shipments BEGIN
          INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(NEW.id,NEW.status,'status','Shipment created',{NOW});
          INSERT INTO events(kind,ref_id,message,created_at) VALUES('shipment_status',NEW.id,'Shipment #'||NEW.id||' was created ('||NEW.origin||' to '||NEW.destination||')',{NOW});
        END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_ship_status AFTER UPDATE OF status ON shipments WHEN OLD.status<>NEW.status BEGIN
          INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(NEW.id,NEW.status,'status','Status changed from '||OLD.status||' to '||NEW.status,{NOW});
          INSERT INTO events(kind,ref_id,message,created_at) VALUES('shipment_status',NEW.id,'Shipment #'||NEW.id||' is now '||NEW.status,{NOW});
        END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_ship_route AFTER UPDATE OF route_choice, traffic ON shipments WHEN OLD.route_choice<>NEW.route_choice OR OLD.traffic<>NEW.traffic BEGIN
          INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(NEW.id,NEW.status,'route','Route or traffic changed: '||OLD.route_choice||' ('||OLD.traffic||') to '||NEW.route_choice||' ('||NEW.traffic||')',{NOW});
          INSERT INTO events(kind,ref_id,message,created_at) VALUES('route_change',NEW.id,'Route change on shipment #'||NEW.id||': now '||NEW.route_choice||' route, '||NEW.traffic||' traffic',{NOW});
        END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_assign AFTER INSERT ON driver_assignments BEGIN
          INSERT INTO events(kind,ref_id,message,created_at) VALUES('driver_assignment',NEW.driver_id,
            (SELECT name FROM drivers WHERE id=NEW.driver_id)||' was assigned to vehicle '||(SELECT reg_no FROM vehicles WHERE id=NEW.vehicle_id),{NOW});
        END""",
    f"""CREATE TRIGGER IF NOT EXISTS trg_alert AFTER INSERT ON alerts WHEN NEW.type IN ('Maintenance','Shipment') BEGIN
          INSERT INTO events(kind,ref_id,message,created_at) VALUES(CASE NEW.type WHEN 'Maintenance' THEN 'maintenance_alert' ELSE 'delay_alert' END,NEW.vehicle_id,NEW.message,{NOW});
        END""",
]


def init():
    for s in SCHEMA:
        db.execute(s)


def demo_driver_login():
    """The 'driver / driver123' demo login shown on the sign-in page, linked to the first driver record."""
    d = db.query("SELECT * FROM drivers ORDER BY id LIMIT 1", one=True)
    if not d or db.query("SELECT id FROM users WHERE username='driver'", one=True):
        return
    uid = db.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES('driver',?,?,'driver')", (db.hash_pw("driver123"), d["name"]))
    db.execute("INSERT INTO user_profiles(user_id,driver_id,email,phone) VALUES(?,?,?,?)", (uid, d["id"], "driver@fleetflow.io", d["phone"]))


def seed():
    """Runs once: profiles, driver logins, fuel types, history for existing shipments, sample inspections."""
    if db.query("SELECT 1 AS x FROM user_profiles LIMIT 1", one=True):
        demo_driver_login()
        return
    emails = {"admin": "admin@fleetflow.io", "manager": "manager@fleetflow.io", "dispatcher": "dispatch@fleetflow.io"}
    for u in db.query("SELECT * FROM users"):
        db.execute("INSERT OR IGNORE INTO user_profiles(user_id,email) VALUES(?,?)", (u["id"], emails.get(u["username"], "")))
    for d in db.query("SELECT * FROM drivers ORDER BY id LIMIT 4"):                       # demo driver logins
        name = d["name"].split()[0].lower()
        if not db.query("SELECT id FROM users WHERE username=?", (name,), one=True):
            uid = db.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,'driver')", (name, db.hash_pw("driver123"), d["name"]))
            db.execute("INSERT INTO user_profiles(user_id,driver_id,email,phone) VALUES(?,?,?,?)", (uid, d["id"], f"{name}@fleetflow.io", d["phone"]))
    for v in db.query("SELECT * FROM vehicles"):
        db.execute("INSERT OR IGNORE INTO vehicle_meta(vehicle_id,fuel_type) VALUES(?,?)",
                   (v["id"], "Petrol" if v["type"] == "Car" else "CNG" if v["reg_no"] == "VAN-207" else "Diesel"))
    deltas = [-35, 20, 55, -10, 90, 5, -20, 40]
    for i, s in enumerate(db.query("SELECT * FROM shipments ORDER BY id")):                # history for shipments that pre-date this feature
        have = db.query("SELECT COUNT(*) AS n FROM shipment_history WHERE shipment_id=?", (s["id"],), one=True)["n"]
        if s["status"] == "Delivered" and s["pickup_time"] and s["eta"]:
            db.execute("DELETE FROM shipment_history WHERE shipment_id=?", (s["id"],))
            start = datetime.fromisoformat(s["pickup_time"])
            end = datetime.fromisoformat(s["eta"]) + timedelta(minutes=deltas[i % len(deltas)])
            for st, note, t in [("Created", "Shipment created", start - timedelta(hours=2)), ("Assigned", "Status changed from Created to Assigned", start - timedelta(hours=1)),
                                ("In Transit", "Status changed from Assigned to In Transit", start), ("Delivered", "Status changed from In Transit to Delivered", end)]:
                db.execute("INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(?,?,'status',?,?)", (s["id"], st, note, t.isoformat(timespec="seconds")))
        elif not have:
            db.execute("INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(?,'Created','status','Shipment created',?)", (s["id"], s["created_at"] or s["pickup_time"]))
            if s["status"] != "Created":
                db.execute("INSERT INTO shipment_history(shipment_id,status,kind,note,created_at) VALUES(?,?,'status',?,?)",
                           (s["id"], s["status"], "Status changed to " + s["status"], datetime.now().isoformat(timespec="seconds")))
    ok = {k: True for k in CHECKS}
    for v in db.query("SELECT * FROM vehicles ORDER BY id LIMIT 3"):
        day = (date.today() - timedelta(days=10 + v["id"] * 3)).isoformat()
        db.execute("INSERT INTO inspections(vehicle_id,inspector,insp_date,odometer_km,checks,result,notes,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (v["id"], "manager", day, 30000 + v["id"] * 4000, json.dumps(ok), "Passed", "Routine inspection", day))
    demo_driver_login()
    db.execute("UPDATE events SET processed=1")                                             # old events must not spam notifications


# ------------------------------------------------------------ helpers
def driver_id_of(user):
    r = db.query("SELECT driver_id FROM user_profiles WHERE user_id=?", (user["id"],), one=True)
    return r["driver_id"] if r else None


def _owns(user, sid):
    did = driver_id_of(user)
    s = db.query("SELECT driver_id, vehicle_id FROM shipments WHERE id=?", (sid,), one=True)
    if not s or not did:
        return False
    if s["driver_id"] == did:
        return True
    a = db.query("SELECT vehicle_id FROM driver_assignments WHERE driver_id=? AND active=1", (did,), one=True)
    return bool(a and s["vehicle_id"] == a["vehicle_id"])


def enforce_driver_owns(user, sid):
    if user["role"] == "driver" and not _owns(user, sid):
        raise HTTPException(403, "This shipment is not assigned to you")


def enforce_driver_status(user, sid, status):
    if user["role"] != "driver":
        return
    enforce_driver_owns(user, sid)
    if status not in ("In Transit", "Delivered", "Delayed"):
        raise HTTPException(403, "Drivers can start, deliver or report a delay on their own shipments")


def my_driver(user):
    did = driver_id_of(user)
    d = db.query("SELECT * FROM drivers WHERE id=?", (did,), one=True) if did else None
    if not d:
        raise HTTPException(400, "This login is not linked to a driver record. Ask an administrator.")
    v = db.query("""SELECT v.*, COALESCE(m.fuel_type,'Diesel') AS fuel_type FROM driver_assignments a JOIN vehicles v ON v.id=a.vehicle_id
                    LEFT JOIN vehicle_meta m ON m.vehicle_id=v.id WHERE a.driver_id=? AND a.active=1""", (did,), one=True)
    return d, v


def create_account(b):
    uname = b.username.strip()
    if b.role not in ROLES:
        raise HTTPException(400, "Role must be Administrator, Fleet Manager, Dispatcher or Driver")
    if not uname or len(b.password) < 8:
        raise HTTPException(400, "Username is required and the password needs at least 8 characters")
    if b.email and "@" not in b.email:
        raise HTTPException(400, "That email address looks wrong")
    if db.query("SELECT id FROM users WHERE lower(username)=?", (uname.lower(),), one=True):
        raise HTTPException(400, "Username already taken")
    did = None
    if b.role == "driver":
        if not b.driver_id or not db.query("SELECT id FROM drivers WHERE id=?", (b.driver_id,), one=True):
            raise HTTPException(400, "A Driver login must be linked to a driver record")
        if db.query("SELECT 1 AS x FROM user_profiles p JOIN users u ON u.id=p.user_id WHERE p.driver_id=? AND u.role='driver'", (b.driver_id,), one=True):
            raise HTTPException(400, "That driver already has a login")
        did = b.driver_id
    uid = db.execute("INSERT INTO users(username,password_hash,full_name,role) VALUES(?,?,?,?)", (uname, db.hash_pw(b.password), b.full_name, b.role))
    db.execute("INSERT INTO user_profiles(user_id,driver_id,email,phone) VALUES(?,?,?,?)", (uid, did, b.email, b.phone))
    return {"ok": True, "id": uid}


# ------------------------------------------------------------ account: profile, settings, password, session
class ProfileIn(BaseModel):
    full_name: str
    email: str = ""
    phone: str = ""


class SettingsIn(BaseModel):
    notify_email: bool
    notify_sms: bool
    notify_push: bool


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class ResetIn(BaseModel):
    password: str


@router.post("/api/logout")
def logout(authorization: Optional[str] = None, user=Depends(current_user)):
    for t, u in list(TOKENS.items()):
        if u is user:
            TOKENS.pop(t, None)
    return {"ok": True}


@router.get("/api/profile")
def get_profile(user=Depends(current_user)):
    p = db.query("SELECT * FROM user_profiles WHERE user_id=?", (user["id"],), one=True) or {}
    out = {"id": user["id"], "username": user["username"], "full_name": user["full_name"], "role": user["role"],
           "role_label": rbac.ROLE_LABEL[user["role"]], "email": p.get("email", ""), "phone": p.get("phone", ""),
           "notify_email": bool(p.get("notify_email", 1)), "notify_sms": bool(p.get("notify_sms", 0)), "notify_push": bool(p.get("notify_push", 1)),
           "permissions": rbac.PERMISSIONS[user["role"]], "driver": None}
    if user["role"] == "driver" and p.get("driver_id"):
        d, v = my_driver(user)
        out["driver"] = {"name": d["name"], "license_no": d["license_no"], "phone": d["phone"], "vehicle": v["reg_no"] if v else None}
    return out


@router.put("/api/profile")
def update_profile(b: ProfileIn, user=Depends(current_user)):
    if not b.full_name.strip():
        raise HTTPException(400, "Name cannot be empty")
    if b.email and "@" not in b.email:
        raise HTTPException(400, "That email address looks wrong")
    db.execute("UPDATE users SET full_name=? WHERE id=?", (b.full_name.strip(), user["id"]))
    db.execute("INSERT OR IGNORE INTO user_profiles(user_id) VALUES(?)", (user["id"],))
    db.execute("UPDATE user_profiles SET email=?, phone=? WHERE user_id=?", (b.email.strip(), b.phone.strip(), user["id"]))
    user["full_name"] = b.full_name.strip()
    return {"ok": True}


@router.put("/api/settings")
def update_settings(b: SettingsIn, user=Depends(current_user)):
    db.execute("INSERT OR IGNORE INTO user_profiles(user_id) VALUES(?)", (user["id"],))
    db.execute("UPDATE user_profiles SET notify_email=?, notify_sms=?, notify_push=? WHERE user_id=?",
               (int(b.notify_email), int(b.notify_sms), int(b.notify_push), user["id"]))
    return {"ok": True}


@router.post("/api/password/change")
def change_password(b: PasswordIn, user=Depends(current_user)):
    row = db.query("SELECT password_hash FROM users WHERE id=?", (user["id"],), one=True)
    if not db.verify_pw(b.old_password, row["password_hash"]):
        raise HTTPException(400, "Your current password is wrong")
    if len(b.new_password) < 8:
        raise HTTPException(400, "The new password needs at least 8 characters")
    if b.new_password == b.old_password:
        raise HTTPException(400, "Choose a password different from the old one")
    db.execute("UPDATE users SET password_hash=? WHERE id=?", (db.hash_pw(b.new_password), user["id"]))
    return {"ok": True}


@router.post("/api/users/{uid}/reset-password")
def reset_password(uid: int, b: ResetIn, user=Depends(roles("admin"))):
    if len(b.password) < 8:
        raise HTTPException(400, "The password needs at least 8 characters")
    if not db.query("SELECT id FROM users WHERE id=?", (uid,), one=True):
        raise HTTPException(404, "User not found")
    db.execute("UPDATE users SET password_hash=? WHERE id=?", (db.hash_pw(b.password), uid))
    for t, u in list(TOKENS.items()):                      # force that user to sign in again
        if u["id"] == uid:
            TOKENS.pop(t, None)
    return {"ok": True}


@router.delete("/api/users/{uid}")
def delete_user(uid: int, user=Depends(roles("admin"))):
    if uid == user["id"]:
        raise HTTPException(400, "You cannot delete your own account")
    db.execute("DELETE FROM users WHERE id=?", (uid,))
    db.execute("DELETE FROM user_profiles WHERE user_id=?", (uid,))
    for t, u in list(TOKENS.items()):
        if u["id"] == uid:
            TOKENS.pop(t, None)
    return {"ok": True}


# ------------------------------------------------------------ driver portal
class FuelSelf(BaseModel):
    litres: float
    cost: float
    odometer_km: int
    log_date: Optional[str] = None


class InspectIn(BaseModel):
    checks: dict
    odometer_km: Optional[int] = None
    notes: str = ""
    vehicle_id: Optional[int] = None


def run_inspection(vehicle_id, driver_id, inspector, checks, odo, notes):
    if not db.query("SELECT id FROM vehicles WHERE id=?", (vehicle_id,), one=True):
        raise HTTPException(404, "Vehicle not found")
    checks = {k: bool(checks.get(k, True)) for k in CHECKS}
    failed = [k for k, v in checks.items() if not v]
    result = "Needs attention" if failed else "Passed"
    iid = db.execute("INSERT INTO inspections(vehicle_id,driver_id,inspector,insp_date,odometer_km,checks,result,notes,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                     (vehicle_id, driver_id, inspector, date.today().isoformat(), odo, json.dumps(checks), result, notes, datetime.now().isoformat(timespec="seconds")))
    booked = []
    if failed:
        reg = db.query("SELECT reg_no FROM vehicles WHERE id=?", (vehicle_id,), one=True)["reg_no"]
        for cat in sorted({FAIL_TO_SERVICE.get(k, "General Inspection") for k in failed}):
            if not db.query("SELECT 1 AS x FROM maintenance WHERE vehicle_id=? AND category=? AND status IN ('Scheduled','In Service')", (vehicle_id, cat), one=True):
                db.execute("INSERT INTO maintenance(vehicle_id,category,scheduled_date,notes,created_at) VALUES(?,?,?,?,?)",
                           (vehicle_id, cat, date.today().isoformat(), "Booked automatically from a failed inspection", datetime.now().isoformat(timespec="seconds")))
                booked.append(cat)
        jobs.add_alert("Maintenance", "high", f"{reg}: inspection failed ({', '.join(CHECKS[k] for k in failed)}). Follow-up service booked.", f"insp:{iid}", vehicle_id)
    return {"id": iid, "result": result, "failed": [CHECKS[k] for k in failed], "services_booked": booked}


@router.get("/api/driver/me")
def driver_me(user=Depends(roles("driver"))):
    d, v = my_driver(user)
    perf = [p for p in m3.driver_perf() if p["id"] == d["id"]][0]
    ships = db.query("""SELECT s.*, v.reg_no AS vehicle FROM shipments s LEFT JOIN vehicles v ON v.id=s.vehicle_id
                        WHERE s.driver_id=? OR (? IS NOT NULL AND s.vehicle_id=?) ORDER BY s.id DESC LIMIT 25""",
                     (d["id"], v["id"] if v else None, v["id"] if v else None))
    return {"driver": d, "vehicle": v, "performance": perf, "shipments": ships,
            "maintenance": m3.m_rows("WHERE m.vehicle_id=?", (v["id"],)) if v else [],
            "last_inspection": db.query("SELECT * FROM inspections WHERE vehicle_id=? ORDER BY id DESC LIMIT 1", (v["id"],), one=True) if v else None}


@router.post("/api/driver/attendance")
def driver_checkin(user=Depends(roles("driver"))):
    d, _ = my_driver(user)
    day = date.today().isoformat()
    db.execute("DELETE FROM attendance WHERE driver_id=? AND att_date=?", (d["id"], day))
    db.execute("INSERT INTO attendance(driver_id,att_date,status) VALUES(?,?,'Present')", (d["id"], day))
    m3.log_activity(d["id"], f"Checked in (Present) for {day}")
    return {"ok": True}


@router.post("/api/driver/fuel")
def driver_fuel(b: FuelSelf, user=Depends(roles("driver"))):
    d, v = my_driver(user)
    if not v:
        raise HTTPException(400, "You have no vehicle assigned")
    if b.litres <= 0 or b.cost < 0 or b.odometer_km <= 0:
        raise HTTPException(400, "Litres and odometer must be positive")
    db.execute("INSERT INTO fuel_logs(vehicle_id,driver_id,log_date,litres,cost,odometer_km,fuel_type) VALUES(?,?,?,?,?,?,?)",
               (v["id"], d["id"], b.log_date or date.today().isoformat(), b.litres, b.cost, b.odometer_km, v["fuel_type"]))
    m3.log_activity(d["id"], f"Logged {b.litres} L of fuel for {v['reg_no']}")
    return {"ok": True}


@router.post("/api/driver/inspection")
def driver_inspection(b: InspectIn, user=Depends(roles("driver"))):
    d, v = my_driver(user)
    if not v:
        raise HTTPException(400, "You have no vehicle assigned")
    r = run_inspection(v["id"], d["id"], user["username"], b.checks, b.odometer_km, b.notes)
    m3.log_activity(d["id"], f"Pre-trip inspection of {v['reg_no']}: {r['result']}")
    return r


# ------------------------------------------------------------ inspections (staff)
@router.get("/api/inspections")
def list_inspections(user=Depends(current_user)):
    rows = db.query("SELECT i.*, v.reg_no FROM inspections i JOIN vehicles v ON v.id=i.vehicle_id ORDER BY i.id DESC LIMIT 60")
    for r in rows:
        r["checks"] = json.loads(r["checks"])
    return {"checks": CHECKS, "rows": rows}


@router.post("/api/inspections")
def add_inspection(b: InspectIn, user=Depends(current_user)):
    if not b.vehicle_id:
        raise HTTPException(400, "Choose a vehicle")
    return run_inspection(b.vehicle_id, None, user["username"], b.checks, b.odometer_km, b.notes)


# ------------------------------------------------------------ notifications
@router.get("/api/notifications")
def list_notifications(unread: int = 0, all: int = 0, user=Depends(current_user)):
    where, args = [], []
    if not (all and user["role"] in ("admin", "manager")):
        where.append("n.user_id=?"); args.append(user["id"])
    if unread:
        where.append("n.is_read=0")
    rows = db.query(f"""SELECT n.*, u.full_name AS recipient FROM notifications n JOIN users u ON u.id=n.user_id
                        {'WHERE ' + ' AND '.join(where) if where else ''} ORDER BY n.id DESC LIMIT 80""", tuple(args))
    for r in rows:
        r["push"] = "push" in r["channels"]
    return rows


@router.post("/api/notifications/read-all")
def notif_read_all(user=Depends(current_user)):
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (user["id"],))
    return {"ok": True}


@router.post("/api/notifications/{nid}/read")
def notif_read(nid: int, user=Depends(current_user)):
    db.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (nid, user["id"]))
    return {"ok": True}


# ------------------------------------------------------------ shipment history + route recalculation
@router.get("/api/shipments/{sid}/history")
def shipment_history(sid: int, user=Depends(current_user)):
    enforce_driver_owns(user, sid)
    return db.query("SELECT * FROM shipment_history WHERE shipment_id=? ORDER BY id", (sid,))


@router.post("/api/shipments/{sid}/recalculate")
async def recalc(sid: int, user=Depends(current_user)):
    s = db.query("SELECT status FROM shipments WHERE id=?", (sid,), one=True)
    if not s:
        raise HTTPException(404, "Shipment not found")
    if s["status"] in ("Delivered", "Cancelled"):
        raise HTTPException(400, "This shipment is already closed")
    r = jobs.recalculate_route(sid, "manual")
    await broadcast(sid)
    return r


# ------------------------------------------------------------ fleet
class FleetIn(BaseModel):
    reg_no: str
    type: str
    capacity_kg: int
    fuel_type: str = "Diesel"


class MetaIn(BaseModel):
    fuel_type: str


FUELS = ("Diesel", "Petrol", "CNG", "Electric")


@router.get("/api/fleet")
def fleet_list(user=Depends(current_user)):
    rows = db.query("""SELECT v.*, COALESCE(m.fuel_type,'Diesel') AS fuel_type, d.name AS driver FROM vehicles v
                       LEFT JOIN vehicle_meta m ON m.vehicle_id=v.id LEFT JOIN driver_assignments a ON a.vehicle_id=v.id AND a.active=1
                       LEFT JOIN drivers d ON d.id=a.driver_id ORDER BY v.id""")
    busy = {r["vehicle_id"] for r in db.query("SELECT vehicle_id FROM shipments WHERE status IN ('Assigned','In Transit','Delayed') AND vehicle_id IS NOT NULL")}
    for r in rows:
        r["vehicle_code"] = f"VEH-{r['id']:03d}"
        r["has_active_shipment"] = r["id"] in busy
    n = lambda st: sum(1 for r in rows if r["status"] == st)
    return {"vehicles": rows, "summary": {"total": len(rows), "available": n("Available"), "on_trip": n("On Trip"), "maintenance": n("Maintenance"),
                                          "utilization_pct": round(100 * len(busy) / len(rows)) if rows else 0}}


@router.post("/api/fleet/register")
def register_vehicle(b: FleetIn, user=Depends(roles("admin", "manager"))):
    reg = b.reg_no.strip().upper()
    if not reg or b.capacity_kg <= 0 or b.fuel_type not in FUELS:
        raise HTTPException(400, "Registration number, a positive capacity and a valid fuel type are required")
    if db.query("SELECT id FROM vehicles WHERE reg_no=?", (reg,), one=True):
        raise HTTPException(400, "That registration number already exists")
    vid = db.execute("INSERT INTO vehicles(reg_no,type,capacity_kg) VALUES(?,?,?)", (reg, b.type, b.capacity_kg))
    db.execute("INSERT OR REPLACE INTO vehicle_meta(vehicle_id,fuel_type) VALUES(?,?)", (vid, b.fuel_type))
    return {"id": vid}


@router.put("/api/vehicles/{vid}/meta")
def set_fuel_type(vid: int, b: MetaIn, user=Depends(roles("admin", "manager"))):
    if b.fuel_type not in FUELS:
        raise HTTPException(400, "Fuel type must be one of " + ", ".join(FUELS))
    db.execute("INSERT OR REPLACE INTO vehicle_meta(vehicle_id,fuel_type) VALUES(?,?)", (vid, b.fuel_type))
    return {"ok": True}


# ------------------------------------------------------------ extra analytics
@router.get("/api/analytics/extra")
def analytics_extra(user=Depends(current_user)):
    series = []
    for s in db.query("SELECT * FROM shipments WHERE status='Delivered' AND eta IS NOT NULL"):
        h = db.query("""SELECT MIN(CASE WHEN status='In Transit' THEN created_at END) AS t0, MAX(CASE WHEN status='Delivered' THEN created_at END) AS t1
                        FROM shipment_history WHERE shipment_id=?""", (s["id"],), one=True)
        if h["t0"] and h["t1"]:
            t0, t1, eta = (datetime.fromisoformat(x) for x in (h["t0"], h["t1"], s["eta"]))
            planned, actual = (eta - t0).total_seconds() / 3600, (t1 - t0).total_seconds() / 3600
            if planned > 0:
                series.append({"id": s["id"], "planned_h": round(planned, 2), "actual_h": round(actual, 2), "on_time": t1 <= eta + timedelta(minutes=5),
                               "error_pct": min(100, abs(actual - planned) / planned * 100)})
    eta = {"delivered_measured": len(series), "series": series[-10:],
           "on_time_rate": round(100 * sum(x["on_time"] for x in series) / len(series)) if series else 0,
           "accuracy": round(sum(100 - x["error_pct"] for x in series) / len(series)) if series else 0,
           "avg_delay_min": round(sum(max(0, x["actual_h"] - x["planned_h"]) for x in series) / len(series) * 60) if series else 0}
    perf = {}
    for s in db.query("SELECT * FROM shipments WHERE route_choice IS NOT NULL"):
        key = s["route_choice"] if s["route_choice"] in ("shortest", "fastest", "avoid", "fuel") else "shortest"
        o = next(x for x in geo.route_options(s["origin"], s["destination"]) if x["key"] == key)
        p = perf.setdefault(key, {"route": key, "shipments": 0, "km": 0, "fuel": 0, "hours": 0})
        p["shipments"] += 1; p["km"] += o["distance_km"]; p["fuel"] += o["fuel_l"]; p["hours"] += o["duration_min"] / 60
    route_perf = [{"route": p["route"], "shipments": p["shipments"], "avg_km": round(p["km"] / p["shipments"]), "avg_fuel_l": round(p["fuel"] / p["shipments"], 1),
                   "avg_hours": round(p["hours"] / p["shipments"], 1)} for p in perf.values()]
    months = db.query("SELECT strftime('%Y-%m', completed_date) AS m, ROUND(SUM(cost)) AS cost FROM maintenance WHERE status='Completed' AND cost IS NOT NULL GROUP BY m ORDER BY m DESC LIMIT 6")[::-1]
    days = []
    for k in range(6, -1, -1):
        d = (date.today() - timedelta(days=k)).isoformat()
        days.append({"day": d[5:], "created": db.query("SELECT COUNT(*) AS n FROM shipment_history WHERE kind='status' AND note='Shipment created' AND substr(created_at,1,10)=?", (d,), one=True)["n"],
                     "delivered": db.query("SELECT COUNT(*) AS n FROM shipment_history WHERE status='Delivered' AND kind='status' AND substr(created_at,1,10)=?", (d,), one=True)["n"]})
    return {"eta": eta, "route_performance": route_perf, "maintenance_trend": months, "shipment_trend": days,
            "active_vehicles": db.query("SELECT COUNT(*) AS n FROM vehicles WHERE status='On Trip'", one=True)["n"],
            "active_shipments": db.query("SELECT COUNT(*) AS n FROM shipments WHERE status IN ('Assigned','In Transit','Delayed')", one=True)["n"]}


# ------------------------------------------------------------ PDF + Excel export
TITLES = {"fleet_utilization": "Fleet utilization report", "fuel": "Fuel consumption report", "maintenance": "Maintenance report",
          "drivers": "Driver performance report", "deliveries": "Delivery performance report", "shipment_history": "Shipment history report"}


def _xlsx(kind, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = kind[:30]
    cols = list(rows[0].keys()) if rows else ["No data"]
    ws.append(cols)
    for r in rows:
        ws.append([r[c] for c in cols])
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0E1A2B"), Alignment(horizontal="center")
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(40, max(12, max([len(str(c))] + [len(str(r[c])) for r in rows]) + 2))
    ws.freeze_panes = "A2"
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def _pdf(kind, rows):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf, st = io.BytesIO(), getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28)
    cols = list(rows[0].keys()) if rows else ["No data"]
    cell = st["BodyText"].clone("cell", fontSize=8, leading=10)
    data = [[Paragraph(f"<b>{c}</b>", cell) for c in cols]] + [[Paragraph(str(r[c]) if r[c] is not None else "", cell) for c in cols] for r in rows]
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0E1A2B")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F4F8")]),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    head = Paragraph(f"<b>FleetFlow - {TITLES.get(kind, kind)}</b>", st["Title"])
    doc.build([head, Paragraph(f"Generated {datetime.now():%d %b %Y %H:%M}", st["Normal"]), Spacer(1, 10), t])
    return buf.getvalue()


@router.get("/api/reports/{kind}.xlsx")
def report_xlsx(kind: str, user=Depends(current_user)):
    return Response(_xlsx(kind, m3.report_rows(kind)), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=fleetflow_{kind}.xlsx"})


@router.get("/api/reports/{kind}.pdf")
def report_pdf(kind: str, user=Depends(current_user)):
    return Response(_pdf(kind, m3.report_rows(kind)), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=fleetflow_{kind}.pdf"})


# ------------------------------------------------------------ install: RBAC + notification middleware
def install(app):
    @app.middleware("http")
    async def rbac_and_notifications(request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path != "/api/login":
            user = TOKENS.get(request.headers.get("authorization", "").replace("Bearer ", ""))
            if user and user.get("exp", 1e18) > time.time() and not rbac.allowed(user["role"], request.method, path):
                return JSONResponse({"detail": f"Your role ({rbac.ROLE_LABEL[user['role']]}) is not allowed to do this"}, status_code=403)
        response = await call_next(request)
        if path.startswith("/api/") and request.method != "GET" and response.status_code < 400:
            asyncio.create_task(asyncio.to_thread(notify.dispatch))        # send queued notifications right away
        return response

    app.include_router(router)
