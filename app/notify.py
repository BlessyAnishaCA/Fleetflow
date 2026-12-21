"""Notification engine. Database triggers write 'events' (shipment status change, route change,
driver assignment, maintenance and delay alerts). dispatch() turns each event into notifications for
the right people on the channels they enabled: in-app, email, SMS and push.
Email needs SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / SMTP_FROM; SMS needs TWILIO_SID / TWILIO_TOKEN / TWILIO_FROM.
Without them email and SMS run in demo mode: the message is recorded, not sent."""
import base64
import os
import smtplib
import threading
import urllib.parse
import urllib.request
from datetime import datetime
from email.message import EmailMessage

from . import db

_lock = threading.Lock()
SUBJECTS = {"shipment_status": "Shipment status update", "route_change": "Route change alert", "driver_assignment": "Driver assignment alert",
            "maintenance_alert": "Maintenance alert", "delay_alert": "Shipment delay alert"}


def send_email(to, subject, body):
    host = os.getenv("SMTP_HOST")
    if not host:
        return "demo"
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "fleetflow@localhost")), to, "[FleetFlow] " + subject
        msg.set_content(body)
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=10) as s:
            s.starttls()
            if os.getenv("SMTP_USER"):
                s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
            s.send_message(msg)
        return "sent"
    except Exception:
        return "failed"


def send_sms(to, body):
    sid, token = os.getenv("TWILIO_SID"), os.getenv("TWILIO_TOKEN")
    if not sid or not token:
        return "demo"
    try:
        data = urllib.parse.urlencode({"To": to, "From": os.getenv("TWILIO_FROM", ""), "Body": body[:300]}).encode()
        req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=data)
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{sid}:{token}".encode()).decode())
        urllib.request.urlopen(req, timeout=10)
        return "sent"
    except Exception:
        return "failed"


def _users(sql, args=()):
    return db.query(f"""SELECT u.id, u.role, p.email, p.phone, COALESCE(p.notify_email,1) AS ne, COALESCE(p.notify_sms,0) AS ns, COALESCE(p.notify_push,1) AS np
                        FROM users u LEFT JOIN user_profiles p ON p.user_id=u.id WHERE {sql}""", args)


def recipients(ev):
    kind, ref = ev["kind"], ev["ref_id"]
    roles = "('admin','manager')" if kind == "maintenance_alert" else "('admin','manager','dispatcher')"
    people = _users(f"u.role IN {roles}")
    driver_id = None
    if kind in ("shipment_status", "route_change"):
        s = db.query("SELECT driver_id, vehicle_id FROM shipments WHERE id=?", (ref,), one=True)
        driver_id = s["driver_id"] if s else None
        if not driver_id and s and s["vehicle_id"]:
            a = db.query("SELECT driver_id FROM driver_assignments WHERE vehicle_id=? AND active=1", (s["vehicle_id"],), one=True)
            driver_id = a["driver_id"] if a else None
    elif kind == "driver_assignment":
        driver_id = ref
    elif ref:                                                    # alerts carry a vehicle id
        a = db.query("SELECT driver_id FROM driver_assignments WHERE vehicle_id=? AND active=1", (ref,), one=True)
        driver_id = a["driver_id"] if a else None
    if driver_id:
        people += _users("u.role='driver' AND p.driver_id=?", (driver_id,))
    return people


def dispatch(limit=100):
    made = 0
    with _lock:
        events = db.query("SELECT * FROM events WHERE processed=0 ORDER BY id LIMIT ?", (limit,))
        for ev in events:
            subject = "Delivery notification" if ev["kind"] == "shipment_status" and "Delivered" in ev["message"] else SUBJECTS.get(ev["kind"], "Notification")
            for u in recipients(ev):
                if db.query("SELECT 1 AS x FROM notifications WHERE event_id=? AND user_id=?", (ev["id"], u["id"]), one=True):
                    continue
                parts = ["in-app"]
                if u["ne"] and u["email"]:
                    parts.append("email" + {"sent": "", "demo": " (demo)", "failed": " (failed)"}[send_email(u["email"], subject, ev["message"])])
                if u["ns"] and u["phone"]:
                    parts.append("sms" + {"sent": "", "demo": " (demo)", "failed": " (failed)"}[send_sms(u["phone"], ev["message"])])
                if u["np"]:
                    parts.append("push")
                db.execute("INSERT OR IGNORE INTO notifications(user_id,subject,body,channels,event_id,created_at) VALUES(?,?,?,?,?,?)",
                           (u["id"], subject, ev["message"], " · ".join(parts), ev["id"], datetime.now().isoformat(timespec="seconds")))
                made += 1
            db.execute("UPDATE events SET processed=1 WHERE id=?", (ev["id"],))
    return {"events": len(events), "notifications": made}
