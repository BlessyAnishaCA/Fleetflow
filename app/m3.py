"""Milestone 3: maintenance, driver assignment, alerts, fuel monitoring, analytics, reports, jobs."""
import asyncio
import csv
import io
import os
import random
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import db, geo, jobs
from .main import current_user, roles

router = APIRouter()
CATEGORIES = ["Oil Change", "Tire Replacement", "Engine Service", "Brake Service", "General Inspection"]
USE_CELERY = bool(os.getenv("FLEETFLOW_USE_CELERY"))

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS maintenance(id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER, category TEXT,
       scheduled_date TEXT, status TEXT DEFAULT 'Scheduled', est_cost REAL DEFAULT 0, cost REAL, odometer_km INTEGER,
       completed_date TEXT, notes TEXT, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS fuel_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, vehicle_id INTEGER, driver_id INTEGER,
       log_date TEXT, litres REAL, cost REAL, odometer_km INTEGER, fuel_type TEXT)""",
    """CREATE TABLE IF NOT EXISTS driver_assignments(id INTEGER PRIMARY KEY AUTOINCREMENT, driver_id INTEGER,
       vehicle_id INTEGER, assigned_at TEXT, active INTEGER DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY AUTOINCREMENT, driver_id INTEGER, att_date TEXT, status TEXT)""",
    """CREATE TABLE IF NOT EXISTS activity_log(id INTEGER PRIMARY KEY AUTOINCREMENT, driver_id INTEGER, action TEXT, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, severity TEXT, message TEXT,
       vehicle_id INTEGER, ref_key TEXT UNIQUE, is_read INTEGER DEFAULT 0, created_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS job_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, mode TEXT, result TEXT, ran_at TEXT)""",
    # Milestone 4: indexes for faster queries
    "CREATE INDEX IF NOT EXISTS idx_ship_status ON shipments(status)",
    "CREATE INDEX IF NOT EXISTS idx_ship_vehicle ON shipments(vehicle_id)",
    "CREATE INDEX IF NOT EXISTS idx_trips_ship ON trips(shipment_id)",
    "CREATE INDEX IF NOT EXISTS idx_trips_driver ON trips(driver_id)",
    "CREATE INDEX IF NOT EXISTS idx_fuel_vehicle ON fuel_logs(vehicle_id, log_date)",
    "CREATE INDEX IF NOT EXISTS idx_maint_vehicle ON maintenance(vehicle_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_alert_read ON alerts(is_read)",
    "CREATE INDEX IF NOT EXISTS idx_att_driver ON attendance(driver_id, att_date)",
]
now_s = lambda: datetime.now().isoformat(timespec="seconds")


def init():
    for s in SCHEMA:
        db.execute(s)


def seed():
    """Demo data so every dashboard has something to show. Runs only once."""
    if db.query("SELECT id FROM maintenance LIMIT 1"):
        return
    rnd, today = random.Random(7), date.today()
    vs, ds = db.query("SELECT * FROM vehicles ORDER BY id"), db.query("SELECT * FROM drivers ORDER BY id")
    for i, v in enumerate(vs):
        cat = CATEGORIES[i % 5]
        done = (today - timedelta(days=rnd.randint(30, 90))).isoformat()
        db.execute("INSERT INTO maintenance(vehicle_id,category,scheduled_date,status,cost,completed_date,created_at,odometer_km) VALUES(?,?,?,?,?,?,?,?)",
                   (v["id"], cat, done, "Completed", rnd.choice([2500, 4200, 6800, 9000]), done, now_s(), 20000 + i * 5000))
    for i, off in enumerate([3, -5, 12, 20, 1]):
        if i < len(vs):
            db.execute("INSERT INTO maintenance(vehicle_id,category,scheduled_date,est_cost,created_at) VALUES(?,?,?,?,?)",
                       (vs[i]["id"], CATEGORIES[(i + 2) % 5], (today + timedelta(days=off)).isoformat(), rnd.choice([3000, 5000, 7500]), now_s()))
    for v in vs:
        odo, ft = 30000 + v["id"] * 4000, "Petrol" if v["type"] == "Car" else "Diesel"
        for k in range(10, 0, -1):
            odo += rnd.randint(550, 950)
            litres = round(rnd.uniform(30, 85) if v["type"] in ("Truck", "Mini Bus") else rnd.uniform(18, 45), 1)
            db.execute("INSERT INTO fuel_logs(vehicle_id,driver_id,log_date,litres,cost,odometer_km,fuel_type) VALUES(?,?,?,?,?,?,?)",
                       (v["id"], ds[v["id"] % len(ds)]["id"] if ds else None, (today - timedelta(days=k * 7 - rnd.randint(0, 3))).isoformat(),
                        litres, round(litres * rnd.uniform(90, 99), 2), odo, ft))
    for i, d in enumerate(ds):
        if i < len(vs):
            db.execute("INSERT INTO driver_assignments(driver_id,vehicle_id,assigned_at) VALUES(?,?,?)", (d["id"], vs[i]["id"], now_s()))
        for k in range(7):
            st = "Leave" if (i == 2 and k == 3) else "Absent" if (i == 1 and k == 5) else "Present"
            db.execute("INSERT INTO attendance(driver_id,att_date,status) VALUES(?,?,?)", (d["id"], (today - timedelta(days=k)).isoformat(), st))
        db.execute("INSERT INTO activity_log(driver_id,action,created_at) VALUES(?,?,?)", (d["id"], "Joined the fleet roster", now_s()))
    pairs = [("Kochi, Kerala", "Thiruvananthapuram, Kerala"), ("Bengaluru, Karnataka", "Mysuru, Karnataka"), ("Pune, Maharashtra", "Mumbai, Maharashtra"),
             ("Chennai, Tamil Nadu", "Coimbatore, Tamil Nadu"), ("Hyderabad, Telangana", "Bengaluru, Karnataka"), ("Mumbai, Maharashtra", "Nashik, Maharashtra")]
    for i, (o, d) in enumerate(pairs):
        if not vs or not ds:
            break
        start = datetime.now() - timedelta(days=3 + i * 4)
        sid = db.execute("INSERT INTO shipments(customer,receiver,origin,destination,vehicle_id,driver_id,status,pickup_time,eta,progress,created_at,lat,lng) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (f"Past Customer {i + 1}", f"Past Receiver {i + 1}", o, d, vs[i % len(vs)]["id"], ds[i % len(ds)]["id"], "Delivered",
                          start.isoformat(), (start + timedelta(hours=9)).isoformat(), 100, start.isoformat(), *geo.coords(d)))
        db.execute("INSERT INTO trips(code,shipment_id,vehicle_id,driver_id,start_time,end_time,status) VALUES(?,?,?,?,?,?,'Completed')",
                   (f"TRP-HIST-{i + 1}", sid, vs[i % len(vs)]["id"], ds[i % len(ds)]["id"], start.isoformat(), (start + timedelta(hours=9)).isoformat()))
    for name in ("maintenance_check", "delay_check"):
        jobs.run_job(name, "startup")


async def scheduler():
    """Built-in scheduler (used when Celery is off): same jobs, every minute."""
    while True:
        await asyncio.sleep(60)
        for n in ("maintenance_check", "delay_check"):
            try:
                await asyncio.to_thread(jobs.run_job, n, "scheduler")
            except Exception:
                pass


# ------------------------------------------------------------ maintenance
class MaintIn(BaseModel):
    vehicle_id: int
    category: str
    scheduled_date: str
    est_cost: float = 0
    notes: str = ""


class DoneIn(BaseModel):
    cost: float
    odometer_km: Optional[int] = None
    notes: str = ""


def m_rows(where="", args=()):
    rows = db.query(f"""SELECT m.*, v.reg_no, v.type AS vtype FROM maintenance m JOIN vehicles v ON v.id=m.vehicle_id
                        {where} ORDER BY m.scheduled_date DESC""", args)
    for r in rows:
        r["days_left"] = (date.fromisoformat(r["scheduled_date"]) - date.today()).days
        r["effective_status"] = "Overdue" if r["status"] == "Scheduled" and r["days_left"] < 0 else r["status"]
    return rows


@router.get("/api/maintenance")
def list_maintenance(user=Depends(current_user)):
    return m_rows()


@router.post("/api/maintenance")
def schedule_maintenance(b: MaintIn, user=Depends(roles("admin", "manager"))):
    if b.category not in CATEGORIES:
        raise HTTPException(400, "Unknown maintenance category")
    if not db.query("SELECT id FROM vehicles WHERE id=?", (b.vehicle_id,), one=True):
        raise HTTPException(404, "Vehicle not found")
    try:
        date.fromisoformat(b.scheduled_date)
    except ValueError:
        raise HTTPException(400, "Invalid date")
    mid = db.execute("INSERT INTO maintenance(vehicle_id,category,scheduled_date,est_cost,notes,created_at) VALUES(?,?,?,?,?,?)",
                     (b.vehicle_id, b.category, b.scheduled_date, b.est_cost, b.notes, now_s()))
    jobs.check_maintenance()
    return m_rows("WHERE m.id=?", (mid,))[0]


@router.post("/api/maintenance/{mid}/start")
def start_service(mid: int, user=Depends(roles("admin", "manager"))):
    m = db.query("SELECT * FROM maintenance WHERE id=?", (mid,), one=True)
    if not m or m["status"] != "Scheduled":
        raise HTTPException(400, "Only a scheduled service can be started")
    v = db.query("SELECT * FROM vehicles WHERE id=?", (m["vehicle_id"],), one=True)
    if v["status"] != "Available":
        raise HTTPException(400, f"Vehicle is {v['status']}; it must be Available to enter service")
    db.execute("UPDATE maintenance SET status='In Service' WHERE id=?", (mid,))
    db.execute("UPDATE vehicles SET status='Maintenance' WHERE id=?", (v["id"],))
    return {"ok": True}


@router.post("/api/maintenance/{mid}/complete")
def complete_service(mid: int, b: DoneIn, user=Depends(roles("admin", "manager"))):
    m = db.query("SELECT * FROM maintenance WHERE id=?", (mid,), one=True)
    if not m or m["status"] not in ("Scheduled", "In Service"):
        raise HTTPException(400, "This service is already closed")
    db.execute("UPDATE maintenance SET status='Completed', cost=?, odometer_km=?, notes=?, completed_date=? WHERE id=?",
               (b.cost, b.odometer_km, b.notes or m["notes"], date.today().isoformat(), mid))
    db.execute("UPDATE vehicles SET status='Available' WHERE id=? AND status='Maintenance'", (m["vehicle_id"],))
    return {"ok": True}


@router.get("/api/maintenance/health")
def vehicle_health(user=Depends(current_user)):
    out = []
    for v in db.query("SELECT * FROM vehicles ORDER BY id"):
        ms = m_rows("WHERE m.vehicle_id=?", (v["id"],))
        overdue = sum(1 for m in ms if m["effective_status"] == "Overdue")
        soon = sum(1 for m in ms if m["status"] == "Scheduled" and 0 <= m["days_left"] <= 7)
        done = [m["completed_date"] for m in ms if m["status"] == "Completed" and m["completed_date"]]
        score = max(0, 100 - 30 * overdue - 10 * soon)
        out.append({"vehicle_id": v["id"], "reg_no": v["reg_no"], "overdue": overdue, "due_soon": soon, "score": score,
                    "last_service": max(done) if done else None,
                    "label": "Good" if score >= 80 else "Attention" if score >= 50 else "Critical"})
    return out


# ------------------------------------------------------------ fuel
class FuelIn(BaseModel):
    vehicle_id: int
    driver_id: Optional[int] = None
    log_date: str
    litres: float
    cost: float
    odometer_km: int
    fuel_type: str = "Diesel"


@router.get("/api/fuel")
def fuel_logs(user=Depends(current_user)):
    return db.query("""SELECT f.*, v.reg_no, d.name AS driver FROM fuel_logs f JOIN vehicles v ON v.id=f.vehicle_id
                       LEFT JOIN drivers d ON d.id=f.driver_id ORDER BY f.log_date DESC, f.id DESC LIMIT 40""")


@router.post("/api/fuel")
def add_fuel(b: FuelIn, user=Depends(roles("admin", "manager", "dispatcher"))):
    if b.litres <= 0 or b.cost < 0 or b.odometer_km <= 0:
        raise HTTPException(400, "Litres and odometer must be positive")
    db.execute("INSERT INTO fuel_logs(vehicle_id,driver_id,log_date,litres,cost,odometer_km,fuel_type) VALUES(?,?,?,?,?,?,?)",
               (b.vehicle_id, b.driver_id, b.log_date, b.litres, b.cost, b.odometer_km, b.fuel_type))
    return {"ok": True}


def fuel_stats():
    per = []
    for v in db.query("SELECT * FROM vehicles ORDER BY id"):
        logs = db.query("SELECT * FROM fuel_logs WHERE vehicle_id=? ORDER BY odometer_km", (v["id"],))
        if not logs:
            continue
        litres, cost = sum(l["litres"] for l in logs), sum(l["cost"] for l in logs)
        km = logs[-1]["odometer_km"] - logs[0]["odometer_km"]
        used = litres - logs[0]["litres"]          # first fill has no distance behind it
        per.append({"reg_no": v["reg_no"], "litres": round(litres, 1), "cost": round(cost), "km": km,
                    "km_per_l": round(km / used, 2) if used > 0 and km > 0 else None,
                    "cost_per_km": round(cost / km, 2) if km > 0 else None})
    weeks = []
    monday = date.today() - timedelta(days=date.today().weekday())
    for k in range(7, -1, -1):
        s = monday - timedelta(weeks=k)
        r = db.query("SELECT COALESCE(SUM(litres),0) l, COALESCE(SUM(cost),0) c FROM fuel_logs WHERE log_date>=? AND log_date<?",
                     (s.isoformat(), (s + timedelta(days=7)).isoformat()), one=True)
        weeks.append({"week": s.strftime("%d %b"), "litres": round(r["l"], 1), "cost": round(r["c"])})
    eff = [p["km_per_l"] for p in per if p["km_per_l"]]
    return {"per_vehicle": per, "weekly": weeks, "total_litres": round(sum(p["litres"] for p in per), 1),
            "total_cost": sum(p["cost"] for p in per), "avg_km_per_l": round(sum(eff) / len(eff), 2) if eff else 0,
            "avg_cost_per_km": round(sum(p["cost_per_km"] for p in per if p["cost_per_km"]) / max(1, len([p for p in per if p["cost_per_km"]])), 2)}


# ------------------------------------------------------------ drivers
class AssignIn(BaseModel):
    driver_id: int
    vehicle_id: int


class AttIn(BaseModel):
    driver_id: int
    status: str
    att_date: Optional[str] = None


def log_activity(driver_id, text):
    db.execute("INSERT INTO activity_log(driver_id,action,created_at) VALUES(?,?,?)", (driver_id, text, now_s()))


def driver_perf():
    out = []
    for d in db.query("SELECT * FROM drivers ORDER BY id"):
        a = db.query("""SELECT a.vehicle_id, v.reg_no FROM driver_assignments a JOIN vehicles v ON v.id=a.vehicle_id
                        WHERE a.driver_id=? AND a.active=1""", (d["id"],), one=True)
        att = db.query("SELECT att_date, status FROM attendance WHERE driver_id=? AND att_date>=date('now','-30 day')", (d["id"],))
        pres, absent = sum(a_["status"] == "Present" for a_ in att), sum(a_["status"] == "Absent" for a_ in att)
        rate = round(100 * pres / (pres + absent)) if pres + absent else 100
        trips = db.query("""SELECT t.status, s.origin, s.destination FROM trips t JOIN shipments s ON s.id=t.shipment_id
                            WHERE t.driver_id=?""", (d["id"],))
        done = [t for t in trips if t["status"] == "Completed"]
        km = round(sum(geo.route_options(t["origin"], t["destination"])[0]["distance_km"] for t in done))
        today = next((x["status"] for x in att if x["att_date"] == date.today().isoformat()), "Not marked")
        out.append({"id": d["id"], "name": d["name"], "phone": d["phone"], "license_no": d["license_no"],
                    "vehicle": a["reg_no"] if a else None, "vehicle_id": a["vehicle_id"] if a else None,
                    "attendance_rate": rate, "today": today, "trips_completed": len(done),
                    "trips_active": sum(t["status"] in ("Scheduled", "In Progress") for t in trips), "km_driven": km,
                    "score": round(0.5 * rate + 0.5 * min(100, len(done) * 25))})
    return out


@router.get("/api/driver-ops")
def driver_ops(user=Depends(current_user)):
    return driver_perf()


@router.get("/api/activity")
def activity(user=Depends(current_user)):
    return db.query("""SELECT a.*, d.name FROM activity_log a JOIN drivers d ON d.id=a.driver_id
                       ORDER BY a.id DESC LIMIT 25""")


@router.post("/api/driver-assignments")
def assign_driver(b: AssignIn, user=Depends(roles("admin", "manager", "dispatcher"))):
    d = db.query("SELECT * FROM drivers WHERE id=?", (b.driver_id,), one=True)
    v = db.query("SELECT * FROM vehicles WHERE id=?", (b.vehicle_id,), one=True)
    if not d or not v:
        raise HTTPException(404, "Driver or vehicle not found")
    if v["status"] == "Maintenance":
        raise HTTPException(400, "That vehicle is in maintenance")
    db.execute("UPDATE driver_assignments SET active=0 WHERE driver_id=? OR vehicle_id=?", (b.driver_id, b.vehicle_id))
    db.execute("INSERT INTO driver_assignments(driver_id,vehicle_id,assigned_at) VALUES(?,?,?)", (b.driver_id, b.vehicle_id, now_s()))
    log_activity(b.driver_id, f"Assigned to vehicle {v['reg_no']} by {user['username']}")
    jobs.add_alert("Driver", "info", f"{d['name']} was assigned to {v['reg_no']}", f"da:{b.driver_id}:{b.vehicle_id}:{now_s()}", v["id"])
    return {"ok": True}


@router.post("/api/driver-assignments/{driver_id}/end")
def end_assignment(driver_id: int, user=Depends(roles("admin", "manager", "dispatcher"))):
    db.execute("UPDATE driver_assignments SET active=0 WHERE driver_id=?", (driver_id,))
    log_activity(driver_id, f"Unassigned from vehicle by {user['username']}")
    return {"ok": True}


@router.post("/api/attendance")
def mark_attendance(b: AttIn, user=Depends(roles("admin", "manager", "dispatcher"))):
    if b.status not in ("Present", "Absent", "Leave"):
        raise HTTPException(400, "Status must be Present, Absent or Leave")
    day = b.att_date or date.today().isoformat()
    db.execute("DELETE FROM attendance WHERE driver_id=? AND att_date=?", (b.driver_id, day))
    db.execute("INSERT INTO attendance(driver_id,att_date,status) VALUES(?,?,?)", (b.driver_id, day, b.status))
    log_activity(b.driver_id, f"Attendance marked {b.status} for {day}")
    return {"ok": True}


# ------------------------------------------------------------ alerts + jobs
@router.get("/api/alerts")
def list_alerts(unread: int = 0, user=Depends(current_user)):
    return db.query(f"SELECT * FROM alerts {'WHERE is_read=0' if unread else ''} ORDER BY id DESC LIMIT 60")


@router.post("/api/alerts/read-all")
def read_all(user=Depends(current_user)):
    db.execute("UPDATE alerts SET is_read=1")
    return {"ok": True}


@router.post("/api/alerts/{aid}/read")
def read_alert(aid: int, user=Depends(current_user)):
    db.execute("UPDATE alerts SET is_read=1 WHERE id=?", (aid,))
    return {"ok": True}


@router.get("/api/jobs")
def list_jobs(user=Depends(current_user)):
    return {"mode": "Celery + Redis" if USE_CELERY else "Built-in scheduler (runs every 60 s)",
            "jobs": [{"name": k, "description": v[1]} for k, v in jobs.JOBS.items()],
            "runs": db.query("SELECT * FROM job_runs ORDER BY id DESC LIMIT 15")}


@router.post("/api/jobs/{name}/run")
def run_now(name: str, user=Depends(roles("admin", "manager"))):
    if name not in jobs.JOBS:
        raise HTTPException(404, "Unknown job")
    if USE_CELERY:
        try:
            from .celery_app import run_job
            run_job.delay(name)
            return {"queued": True}
        except Exception:
            raise HTTPException(503, "Celery/Redis is not reachable. Start Redis and the worker, or unset FLEETFLOW_USE_CELERY.")
    return jobs.run_job(name, "manual")


# ------------------------------------------------------------ analytics + reports
@router.get("/api/analytics")
def analytics(user=Depends(current_user)):
    vs = db.query("SELECT * FROM vehicles")
    by_status = {}
    for v in vs:
        by_status[v["status"]] = by_status.get(v["status"], 0) + 1
    busy = db.query("SELECT COUNT(DISTINCT vehicle_id) n FROM shipments WHERE status IN ('Assigned','In Transit','Delayed') AND vehicle_id IS NOT NULL", one=True)["n"]
    ships = db.query("SELECT * FROM shipments")
    sh = {}
    for s in ships:
        sh[s["status"]] = sh.get(s["status"], 0) + 1
    active = len(ships) - sh.get("Cancelled", 0)
    mins = [(datetime.fromisoformat(s["eta"]) - datetime.fromisoformat(s["pickup_time"])).total_seconds() / 60 for s in ships if s["eta"] and s["pickup_time"]]
    route, traffic = {}, {}
    for s in ships:
        route[s["route_choice"]] = route.get(s["route_choice"], 0) + 1
        traffic[s["traffic"]] = traffic.get(s["traffic"], 0) + 1
    ms = m_rows()
    mstatus, mcost = {}, {}
    for m in ms:
        mstatus[m["effective_status"]] = mstatus.get(m["effective_status"], 0) + 1
        if m["status"] == "Completed" and m["cost"]:
            mcost[m["category"]] = mcost.get(m["category"], 0) + m["cost"]
    return {"fleet": {"total": len(vs), "by_status": by_status, "utilization_pct": round(100 * busy / len(vs)) if vs else 0, "busy": busy},
            "logistics": {"by_status": sh, "completion_rate": round(100 * sh.get("Delivered", 0) / active) if active else 0,
                          "avg_eta_minutes": round(sum(mins) / len(mins)) if mins else 0, "route_choice": route, "traffic": traffic},
            "maintenance": {"by_status": mstatus, "cost_by_category": mcost, "open": sum(1 for m in ms if m["status"] in ("Scheduled", "In Service"))},
            "fuel": fuel_stats(), "drivers": driver_perf(), "unread_alerts": db.query("SELECT COUNT(*) n FROM alerts WHERE is_read=0", one=True)["n"]}


def csv_response(name, rows):
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={name}.csv"})


def report_rows(kind):
    if kind == "fuel":
        rows = [{"vehicle": r["reg_no"], "total_litres": r["litres"], "total_cost": r["cost"], "km_driven": r["km"],
                 "km_per_litre": r["km_per_l"], "cost_per_km": r["cost_per_km"]} for r in fuel_stats()["per_vehicle"]]
    elif kind == "maintenance":
        rows = [{"vehicle": m["reg_no"], "category": m["category"], "scheduled_date": m["scheduled_date"], "status": m["effective_status"],
                 "cost": m["cost"] if m["cost"] is not None else m["est_cost"], "completed_date": m["completed_date"]} for m in m_rows()]
    elif kind == "drivers":
        rows = [{k: p[k] for k in ("name", "vehicle", "attendance_rate", "trips_completed", "trips_active", "km_driven", "score")} for p in driver_perf()]
    elif kind == "fleet_utilization":
        rows = [{"vehicle": v["reg_no"], "type": v["type"], "status": v["status"],
                 "shipments_handled": db.query("SELECT COUNT(*) n FROM shipments WHERE vehicle_id=?", (v["id"],), one=True)["n"]}
                for v in db.query("SELECT * FROM vehicles")]
    elif kind == "deliveries":
        rows = [{"id": s["id"], "customer": s["customer"], "origin": s["origin"], "destination": s["destination"],
                 "status": s["status"], "eta": s["eta"], "traffic": s["traffic"]} for s in db.query("SELECT * FROM shipments ORDER BY id")]
    elif kind == "shipment_history":
        rows = db.query("""SELECT h.shipment_id AS shipment, s.customer, h.status, h.note, h.created_at AS time
                           FROM shipment_history h JOIN shipments s ON s.id=h.shipment_id ORDER BY h.shipment_id, h.id""")
    else:
        raise HTTPException(404, "Unknown report")
    return rows


@router.get("/api/reports/{kind}.csv")
def report(kind: str, user=Depends(current_user)):
    return csv_response(f"fleetflow_{kind}", report_rows(kind))
