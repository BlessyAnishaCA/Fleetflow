"""Background job logic (Milestone 3). These plain functions are run either by
Celery workers (when FLEETFLOW_USE_CELERY=1) or by the built-in scheduler."""
import json
from datetime import date, datetime

from . import db


def add_alert(kind, severity, message, key, vehicle_id=None):
    """Create an alert once. 'key' stops the same alert being created again and again."""
    if db.query("SELECT id FROM alerts WHERE ref_key=?", (key,), one=True):
        return False
    db.execute("INSERT INTO alerts(type,severity,message,vehicle_id,ref_key,created_at) VALUES(?,?,?,?,?,?)",
               (kind, severity, message, vehicle_id, key, datetime.now().isoformat(timespec="seconds")))
    return True


def check_maintenance():
    today, created = date.today(), 0
    rows = db.query("""SELECT m.*, v.reg_no FROM maintenance m JOIN vehicles v ON v.id=m.vehicle_id
                       WHERE m.status='Scheduled'""")
    for m in rows:
        left = (date.fromisoformat(m["scheduled_date"]) - today).days
        if left < 0:
            created += add_alert("Maintenance", "high", f"{m['reg_no']}: {m['category']} is overdue by {-left} day(s)",
                                 f"mo:{m['id']}", m["vehicle_id"])
        elif left <= 3:
            created += add_alert("Maintenance", "medium", f"{m['reg_no']}: {m['category']} is due in {left} day(s)",
                                 f"md:{m['id']}", m["vehicle_id"])
    return {"checked": len(rows), "alerts_created": created}


def check_delays():
    now, created = datetime.now(), 0
    rows = db.query("SELECT * FROM shipments WHERE status='In Transit' AND eta IS NOT NULL")
    for s in rows:
        if datetime.fromisoformat(s["eta"]) < now:
            created += add_alert("Shipment", "high", f"Shipment #{s['id']} ({s['origin']} → {s['destination']}) is past its ETA",
                                 f"sd:{s['id']}", s["vehicle_id"])
    return {"checked": len(rows), "alerts_created": created}


def daily_report():
    n = lambda sql: db.query(sql, one=True)["n"]
    return {"date": date.today().isoformat(),
            "shipments_in_transit": n("SELECT COUNT(*) n FROM shipments WHERE status='In Transit'"),
            "shipments_delivered": n("SELECT COUNT(*) n FROM shipments WHERE status='Delivered'"),
            "maintenance_open": n("SELECT COUNT(*) n FROM maintenance WHERE status IN ('Scheduled','In Service')"),
            "unread_alerts": n("SELECT COUNT(*) n FROM alerts WHERE is_read=0"),
            "fuel_litres_7d": round(db.query("SELECT COALESCE(SUM(litres),0) n FROM fuel_logs WHERE log_date>=date('now','-7 day')", one=True)["n"], 1)}


JOBS = {
    "maintenance_check": (check_maintenance, "Scans the maintenance schedule and raises due / overdue alerts"),
    "delay_check": (check_delays, "Finds In Transit shipments that are past their ETA and raises alerts"),
    "daily_report": (daily_report, "Builds the daily operations summary"),
}


def run_job(name, mode="manual"):
    result = JOBS[name][0]()
    db.execute("INSERT INTO job_runs(name,mode,result,ran_at) VALUES(?,?,?,?)",
               (name, mode, json.dumps(result), datetime.now().isoformat(timespec="seconds")))
    return result
