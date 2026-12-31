"""Final milestone: the role matrix, driver portal, accounts, Delayed + recalculation, history,
notifications, inspections, fleet details, extra analytics, PDF / Excel export."""
import uuid

import pytest

from app import rbac
from app.main import TOKENS
from conftest import _login, make_shipment


@pytest.fixture(scope="session")
def rajesh(client):
    return _login(client, "rajesh", "driver123")


# ---------- role matrix ----------
@pytest.mark.parametrize("role,method,path,ok", [
    ("admin", "GET", "/api/users", True), ("manager", "GET", "/api/users", False), ("dispatcher", "GET", "/api/users", False), ("driver", "GET", "/api/users", False),
    ("manager", "GET", "/api/system", True), ("dispatcher", "GET", "/api/system", False), ("driver", "GET", "/api/system", False),
    ("manager", "POST", "/api/vehicles", True), ("dispatcher", "POST", "/api/vehicles", False), ("driver", "POST", "/api/vehicles", False),
    ("manager", "POST", "/api/maintenance", True), ("dispatcher", "POST", "/api/maintenance", False),
    ("dispatcher", "POST", "/api/shipments", True), ("driver", "POST", "/api/shipments", False),
    ("dispatcher", "POST", "/api/driver-assignments", False), ("manager", "POST", "/api/driver-assignments", True), ("driver", "POST", "/api/driver-assignments", False),
    ("dispatcher", "GET", "/api/vehicles", True), ("driver", "GET", "/api/vehicles", False), ("driver", "GET", "/api/shipments", False),
    ("dispatcher", "GET", "/api/analytics", True), ("driver", "GET", "/api/analytics", False),
    ("manager", "GET", "/api/reports/fuel.csv", True), ("dispatcher", "GET", "/api/reports/fuel.pdf", False), ("dispatcher", "GET", "/api/reports/deliveries.pdf", True),
    ("driver", "GET", "/api/reports/deliveries.csv", False),
    ("driver", "GET", "/api/driver/me", True), ("dispatcher", "GET", "/api/driver/me", False), ("admin", "GET", "/api/driver/me", False),
    ("driver", "GET", "/api/profile", True), ("driver", "GET", "/api/notifications", True), ("driver", "POST", "/api/password/change", True),
    ("manager", "GET", "/api/jobs", True), ("dispatcher", "GET", "/api/jobs", False),
])
def test_role_matrix(role, method, path, ok):
    assert rbac.allowed(role, method, path) is ok


def test_roles_enforced_over_http(client, admin, manager, dispatcher, rajesh):
    assert client.get("/api/users", headers=admin).status_code == 200
    assert client.get("/api/users", headers=manager).status_code == 403
    assert client.get("/api/system", headers=dispatcher).status_code == 403
    for p in ("/api/shipments", "/api/vehicles", "/api/analytics", "/api/dashboard", "/api/fuel", "/api/alerts", "/api/maintenance"):
        assert client.get(p, headers=rajesh).status_code == 403, p
    assert client.get("/api/driver/me", headers=dispatcher).status_code == 403
    assert client.post("/api/shipments", headers=rajesh, json={}).status_code == 403


def test_token_expiry_and_logout(client):
    h = _login(client, "dispatcher", "dispatcher123")
    token = h["Authorization"].split()[1]
    assert client.get("/api/me", headers=h).status_code == 200
    TOKENS[token]["exp"] = 0
    assert client.get("/api/me", headers=h).status_code == 401
    h2 = _login(client, "dispatcher", "dispatcher123")
    assert client.post("/api/logout", headers=h2).status_code == 200
    assert client.get("/api/me", headers=h2).status_code == 401


# ---------- accounts, profile, settings, passwords ----------
def test_account_creation_rules(client, admin, manager):
    base = {"username": "u" + uuid.uuid4().hex[:6], "password": "longenough1", "full_name": "T", "role": "dispatcher"}
    assert client.post("/api/users", json=dict(base, role="pilot"), headers=admin).status_code == 400
    assert client.post("/api/users", json=dict(base, password="short"), headers=admin).status_code == 400
    assert client.post("/api/users", json=dict(base, role="driver"), headers=admin).status_code == 400            # driver needs a driver record
    assert client.post("/api/users", json=dict(base, role="driver", driver_id=1), headers=admin).status_code == 400  # driver 1 already has a login
    d = client.post("/api/drivers", json={"name": "New Driver", "phone": "9", "license_no": "X-1"}, headers=manager).json()
    assert client.post("/api/users", json=dict(base, role="driver", driver_id=d["id"]), headers=admin).status_code == 200
    assert client.post("/api/users", json=base, headers=admin).status_code == 400                                   # username taken (same name)


def test_password_management(client, admin):
    name = "p" + uuid.uuid4().hex[:6]
    client.post("/api/users", json={"username": name, "password": "initialpw1", "full_name": "P", "role": "dispatcher"}, headers=admin)
    h = _login(client, name, "initialpw1")
    assert client.post("/api/password/change", json={"old_password": "wrong", "new_password": "brandnew123"}, headers=h).status_code == 400
    assert client.post("/api/password/change", json={"old_password": "initialpw1", "new_password": "short"}, headers=h).status_code == 400
    assert client.post("/api/password/change", json={"old_password": "initialpw1", "new_password": "initialpw1"}, headers=h).status_code == 400
    assert client.post("/api/password/change", json={"old_password": "initialpw1", "new_password": "brandnew123"}, headers=h).status_code == 200
    assert client.post("/api/login", json={"username": name, "password": "initialpw1"}).status_code == 401
    assert client.post("/api/login", json={"username": name, "password": "brandnew123"}).status_code == 200
    uid = [u for u in client.get("/api/users", headers=admin).json() if u["username"] == name][0]["id"]
    # the Administrator can no longer reset or change another user's password
    assert client.post(f"/api/users/{uid}/reset-password", json={"password": "resetpass99"}, headers=admin).status_code in (404, 405)
    assert client.put(f"/api/users/{uid}", json={"password": "resetpass99"}, headers=admin).status_code in (404, 405)
    assert client.post("/api/login", json={"username": name, "password": "resetpass99"}).status_code == 401
    assert client.post("/api/login", json={"username": name, "password": "brandnew123"}).status_code == 200   # their own password still works
    assert client.delete(f"/api/users/{uid}", headers=admin).status_code == 200
    assert client.post("/api/login", json={"username": name, "password": "brandnew123"}).status_code == 401


def test_profile_and_settings(client, dispatcher):
    p = client.get("/api/profile", headers=dispatcher).json()
    assert p["role_label"] == "Dispatcher" and p["permissions"]
    assert client.put("/api/profile", json={"full_name": "Dev D", "email": "bad", "phone": "1"}, headers=dispatcher).status_code == 400
    assert client.put("/api/profile", json={"full_name": "Dev D", "email": "dev@x.io", "phone": "9000"}, headers=dispatcher).status_code == 200
    assert client.put("/api/settings", json={"notify_email": False, "notify_sms": True, "notify_push": True}, headers=dispatcher).status_code == 200
    p = client.get("/api/profile", headers=dispatcher).json()
    assert p["email"] == "dev@x.io" and p["notify_sms"] is True and p["notify_email"] is False


# ---------- driver portal ----------
def test_driver_portal_and_ownership(client, manager, rajesh, vehicle):
    me = client.get("/api/driver/me", headers=rajesh).json()
    assert me["driver"]["name"] == "Rajesh Kumar" and "performance" in me
    s = make_shipment(client, manager)
    client.post("/api/trips", headers=manager, json={"shipment_id": s["id"], "vehicle_id": vehicle["id"], "driver_id": 1, "start_time": "2026-12-20T09:00", "end_time": "2026-12-20T18:00"})
    assert client.get(f"/api/shipments/{s['id']}", headers=rajesh).status_code == 200                        # own
    other = make_shipment(client, manager)
    assert client.get(f"/api/shipments/{other['id']}", headers=rajesh).status_code == 403                    # not theirs
    assert client.post(f"/api/shipments/{s['id']}/status", json={"status": "Cancelled"}, headers=rajesh).status_code == 403
    assert client.post(f"/api/shipments/{s['id']}/status", json={"status": "In Transit"}, headers=rajesh).status_code == 200
    assert client.post(f"/api/shipments/{s['id']}/location", json={"progress": 5}, headers=rajesh).status_code == 403
    assert client.post(f"/api/shipments/{s['id']}/status", json={"status": "Delivered"}, headers=rajesh).status_code == 200
    assert client.post(f"/api/shipments/{other['id']}/status", json={"status": "In Transit"}, headers=rajesh).status_code == 403


def test_driver_self_service(client, admin, manager, vehicle):
    d = client.post("/api/drivers", json={"name": "Self Serve", "phone": "9", "license_no": "S-9"}, headers=manager).json()
    name = "d" + uuid.uuid4().hex[:6]
    client.post("/api/users", json={"username": name, "password": "driverpw99", "full_name": "Self Serve", "role": "driver", "driver_id": d["id"]}, headers=admin)
    h = _login(client, name, "driverpw99")
    assert client.post("/api/driver/fuel", json={"litres": 10, "cost": 900, "odometer_km": 100}, headers=h).status_code == 400     # no vehicle yet
    client.post("/api/driver-assignments", json={"driver_id": d["id"], "vehicle_id": vehicle["id"]}, headers=manager)
    assert client.post("/api/driver/attendance", headers=h).status_code == 200
    assert client.post("/api/driver/fuel", json={"litres": 10, "cost": 900, "odometer_km": 100}, headers=h).status_code == 200
    assert client.post("/api/driver/fuel", json={"litres": -1, "cost": 900, "odometer_km": 100}, headers=h).status_code == 400
    r = client.post("/api/driver/inspection", json={"checks": {"brakes": False}, "odometer_km": 120}, headers=h).json()
    assert r["result"] == "Needs attention" and r["services_booked"] == ["Brake Service"]
    me = client.get("/api/driver/me", headers=h).json()
    assert me["vehicle"]["reg_no"] == vehicle["reg_no"] and me["performance"]["today"] == "Present"
    assert any(m["category"] == "Brake Service" for m in me["maintenance"])


# ---------- inspections ----------
def test_inspection_pass_and_fail(client, manager, vehicle):
    ok = client.post("/api/inspections", json={"vehicle_id": vehicle["id"], "checks": {}, "odometer_km": 10}, headers=manager).json()
    assert ok["result"] == "Passed" and ok["services_booked"] == []
    bad = client.post("/api/inspections", json={"vehicle_id": vehicle["id"], "checks": {"tires": False, "lights": False}}, headers=manager).json()
    assert bad["result"] == "Needs attention" and set(bad["services_booked"]) == {"Tire Replacement", "General Inspection"}
    again = client.post("/api/inspections", json={"vehicle_id": vehicle["id"], "checks": {"tires": False}}, headers=manager).json()
    assert again["services_booked"] == []                                              # no duplicate bookings
    assert any(i["vehicle_id"] == vehicle["id"] for i in client.get("/api/inspections", headers=manager).json()["rows"])


# ---------- Delayed, history, recalculation ----------
def test_delay_flow_recalculation_and_history(client, manager, vehicle):
    s = make_shipment(client, manager, vehicle["id"])
    sid = s["id"]
    client.post(f"/api/shipments/{sid}/status", json={"status": "In Transit"}, headers=manager)
    client.post(f"/api/shipments/{sid}/eta", json={"route": "shortest", "traffic": "normal", "departure": "2020-01-01T00:00"}, headers=manager)   # ETA far in the past
    r = client.post("/api/jobs/delay_check/run", headers=manager).json()
    assert r["alerts_created"] >= 1
    d = client.get(f"/api/shipments/{sid}", headers=manager).json()
    assert d["status"] == "Delayed" and d["eta"] > "2026"                              # new ETA is in the future
    assert client.post(f"/api/shipments/{sid}/location", json={"progress": 30}, headers=manager).status_code == 200   # still moves
    assert "Delayed" in [x["status"] for x in client.get("/api/shipments", headers=manager).json() if x["id"] == sid]
    assert client.post(f"/api/shipments/{sid}/status", json={"status": "In Transit"}, headers=manager).json()["status"] == "In Transit"   # resume
    assert client.post(f"/api/shipments/{sid}/status", json={"status": "Delayed"}, headers=manager).json()["status"] == "Delayed"
    assert client.post(f"/api/shipments/{sid}/status", json={"status": "Delivered"}, headers=manager).json()["status"] == "Delivered"
    notes = [h["note"] for h in client.get(f"/api/shipments/{sid}/history", headers=manager).json()]
    assert notes[0] == "Shipment created" and any("to Delayed" in n for n in notes) and any("to Delivered" in n for n in notes)
    assert client.post(f"/api/shipments/{sid}/recalculate", headers=manager).status_code == 400   # closed


def test_only_in_transit_can_be_marked_delayed(client, manager, vehicle):
    s = make_shipment(client, manager, vehicle["id"])
    assert client.post(f"/api/shipments/{s['id']}/status", json={"status": "Delayed"}, headers=manager).status_code == 400


def test_recalculation_chooses_traffic_avoidance_in_heavy_traffic(client, manager):
    s = make_shipment(client, manager)
    client.post(f"/api/shipments/{s['id']}/eta", json={"route": "shortest", "traffic": "normal", "departure": "2026-12-20T09:00"}, headers=manager)
    assert client.post(f"/api/shipments/{s['id']}/recalculate", headers=manager).json()["route"] == "fastest"     # clear roads: fastest
    client.post(f"/api/shipments/{s['id']}/eta", json={"route": "fastest", "traffic": "heavy", "departure": "2026-12-20T09:00"}, headers=manager)
    assert client.post(f"/api/shipments/{s['id']}/recalculate", headers=manager).json()["route"] == "avoid"       # heavy traffic: avoid it
    h = client.get(f"/api/shipments/{s['id']}/history", headers=manager).json()
    assert any(x["kind"] == "route" for x in h)


# ---------- notifications ----------
def test_notifications_reach_the_right_people(client, dispatcher, manager, rajesh, vehicle):
    client.post("/api/jobs/notification_dispatch/run", headers=manager)                   # flush older events
    for h in (manager, dispatcher, rajesh):
        client.post("/api/notifications/read-all", headers=h)
    s = make_shipment(client, manager)
    client.post("/api/trips", headers=manager, json={"shipment_id": s["id"], "vehicle_id": vehicle["id"], "driver_id": 1, "start_time": "2026-12-20T09:00", "end_time": "2026-12-20T18:00"})
    client.post(f"/api/shipments/{s['id']}/status", json={"status": "In Transit"}, headers=manager)
    client.post(f"/api/shipments/{s['id']}/eta", json={"route": "fastest", "traffic": "heavy", "departure": "2026-12-20T09:00"}, headers=manager)
    client.post("/api/jobs/notification_dispatch/run", headers=manager)                   # (changes are normally sent right away by the server)
    mine = client.get("/api/notifications", headers=dispatcher).json()
    subjects = {n["subject"] for n in mine}
    assert "Shipment status update" in subjects and "Route change alert" in subjects
    assert any("email (demo)" in n["channels"] for n in mine)                           # no SMTP configured: demo mode
    drv = client.get("/api/notifications", headers=rajesh).json()
    assert any(f"#{s['id']}" in n["body"] for n in drv)                                 # the driver of that shipment is told
    first = mine[0]["id"]
    client.post(f"/api/notifications/{first}/read", headers=dispatcher)
    assert all(n["id"] != first for n in client.get("/api/notifications?unread=1", headers=dispatcher).json())
    assert len(client.get("/api/notifications?all=1", headers=manager).json()) >= len(mine)


def test_dispatch_is_idempotent(client, manager):
    client.post("/api/jobs/notification_dispatch/run", headers=manager)
    assert client.post("/api/jobs/notification_dispatch/run", headers=manager).json()["notifications"] == 0


def test_maintenance_alerts_go_to_managers_not_dispatchers(client, manager, dispatcher, vehicle):
    client.post("/api/jobs/notification_dispatch/run", headers=manager)
    client.post("/api/maintenance", headers=manager, json={"vehicle_id": vehicle["id"], "category": "Oil Change", "scheduled_date": "2020-03-03"})
    client.post("/api/jobs/notification_dispatch/run", headers=manager)
    key = vehicle["reg_no"]
    assert any(key in n["body"] for n in client.get("/api/notifications", headers=manager).json())
    assert not any(key in n["body"] for n in client.get("/api/notifications", headers=dispatcher).json())


# ---------- fleet ----------
def test_fleet_details_and_registration(client, manager, dispatcher):
    f = client.get("/api/fleet", headers=dispatcher).json()
    v = f["vehicles"][0]
    assert {"vehicle_code", "reg_no", "type", "capacity_kg", "fuel_type", "driver", "status"} <= set(v) and v["vehicle_code"].startswith("VEH-")
    assert {"total", "available", "on_trip", "maintenance", "utilization_pct"} <= set(f["summary"])
    reg = "EV-" + uuid.uuid4().hex[:5].upper()
    body = {"reg_no": reg, "type": "Van", "capacity_kg": 900, "fuel_type": "Electric"}
    assert client.post("/api/fleet/register", json=body, headers=dispatcher).status_code == 403
    assert client.post("/api/fleet/register", json=dict(body, fuel_type="Steam"), headers=manager).status_code == 400
    assert client.post("/api/fleet/register", json=body, headers=manager).status_code == 200
    assert client.post("/api/fleet/register", json=body, headers=manager).status_code == 400
    row = [x for x in client.get("/api/fleet", headers=manager).json()["vehicles"] if x["reg_no"] == reg][0]
    assert row["fuel_type"] == "Electric"
    assert client.put(f"/api/vehicles/{row['id']}/meta", json={"fuel_type": "CNG"}, headers=dispatcher).status_code == 403
    assert client.put(f"/api/vehicles/{row['id']}/meta", json={"fuel_type": "CNG"}, headers=manager).status_code == 200


# ---------- analytics + exports ----------
def test_extra_analytics(client, manager, dispatcher):
    a = client.get("/api/analytics/extra", headers=dispatcher).json()
    assert a["eta"]["delivered_measured"] >= 3 and 0 <= a["eta"]["accuracy"] <= 100 and 0 <= a["eta"]["on_time_rate"] <= 100
    assert a["route_performance"] and len(a["shipment_trend"]) == 7 and "active_vehicles" in a


def test_excel_and_pdf_export(client, manager, dispatcher):
    for kind in ("fuel", "maintenance", "drivers", "fleet_utilization", "deliveries", "shipment_history"):
        x = client.get(f"/api/reports/{kind}.xlsx", headers=manager)
        assert x.status_code == 200 and x.content[:2] == b"PK" and "spreadsheetml" in x.headers["content-type"], kind
        p = client.get(f"/api/reports/{kind}.pdf", headers=manager)
        assert p.status_code == 200 and p.content[:4] == b"%PDF", kind
    assert client.get("/api/reports/deliveries.xlsx", headers=dispatcher).status_code == 200
    assert client.get("/api/reports/fuel.xlsx", headers=dispatcher).status_code == 403
    assert client.get("/api/reports/nope.pdf", headers=manager).status_code == 404
    csv = client.get("/api/reports/shipment_history.csv", headers=manager)
    assert csv.status_code == 200 and "Shipment created" in csv.text


def test_dispatcher_has_no_trip_or_driver_features(client, dispatcher, manager, admin):
    gone = [("GET", "/api/trips"), ("POST", "/api/trips"), ("GET", "/api/availability"), ("GET", "/api/driver-ops"),
            ("POST", "/api/driver-assignments"), ("POST", "/api/attendance"), ("GET", "/api/activity"), ("POST", "/api/drivers")]
    for m, path in gone:
        assert client.request(m, path, json={}, headers=dispatcher).status_code == 403, (m, path)
    for path in ["/api/trips", "/api/availability", "/api/driver-ops", "/api/activity"]:      # the Fleet Manager keeps them
        assert client.get(path, headers=manager).status_code == 200, path
    for path in ["/api/shipments", "/api/vehicles", "/api/analytics", "/api/dashboard", "/api/alerts"]:   # dispatcher's other pages still work
        assert client.get(path, headers=dispatcher).status_code == 200, path
