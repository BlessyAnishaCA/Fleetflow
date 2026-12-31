"""Milestones 3 and 4: maintenance, drivers, fuel, alerts, jobs, analytics, reports, system."""
import time


def vehicle_row(client, manager, vid):
    return [v for v in client.get("/api/vehicles", headers=manager).json() if v["id"] == vid][0]


def test_maintenance_lifecycle_and_vehicle_status(client, manager, vehicle):
    m = client.post("/api/maintenance", headers=manager, json={"vehicle_id": vehicle["id"], "category": "Oil Change", "scheduled_date": "2020-01-01"}).json()
    assert m["effective_status"] == "Overdue"
    health = [h for h in client.get("/api/maintenance/health", headers=manager).json() if h["reg_no"] == vehicle["reg_no"]][0]
    assert health["overdue"] == 1 and health["score"] == 70
    assert client.post(f"/api/maintenance/{m['id']}/start", headers=manager).status_code == 200
    assert vehicle_row(client, manager, vehicle["id"])["status"] == "Maintenance"
    assert client.post(f"/api/maintenance/{m['id']}/complete", json={"cost": 1500}, headers=manager).status_code == 200
    assert vehicle_row(client, manager, vehicle["id"])["status"] == "Available"
    assert client.post(f"/api/maintenance/{m['id']}/start", headers=manager).status_code == 400   # already closed


def test_maintenance_validation_and_roles(client, dispatcher, manager, vehicle):
    body = {"vehicle_id": vehicle["id"], "category": "Oil Change", "scheduled_date": "2026-12-30"}
    assert client.post("/api/maintenance", json=body, headers=dispatcher).status_code == 403
    assert client.post("/api/maintenance", json=dict(body, category="Paint Job"), headers=manager).status_code == 400
    assert client.post("/api/maintenance", json=dict(body, scheduled_date="not-a-date"), headers=manager).status_code == 400


def test_alert_created_once(client, manager, vehicle):
    client.post("/api/maintenance", headers=manager, json={"vehicle_id": vehicle["id"], "category": "Brake Service", "scheduled_date": "2020-02-02"})
    first = client.post("/api/jobs/maintenance_check/run", headers=manager).json()
    second = client.post("/api/jobs/maintenance_check/run", headers=manager).json()
    assert second["alerts_created"] == 0 and "checked" in first
    assert any("overdue" in a["message"] for a in client.get("/api/alerts", headers=manager).json())


def test_alert_read_flow(client, manager):
    assert client.post("/api/alerts/read-all", headers=manager).status_code == 200
    assert client.get("/api/alerts?unread=1", headers=manager).json() == []


def test_jobs_listing_and_permissions(client, manager, dispatcher):
    j = client.get("/api/jobs", headers=manager).json()
    assert {x["name"] for x in j["jobs"]} == {"maintenance_check", "delay_check", "daily_report", "notification_dispatch"}
    assert client.post("/api/jobs/daily_report/run", headers=dispatcher).status_code == 403
    assert client.post("/api/jobs/unknown/run", headers=manager).status_code == 404
    assert "date" in client.post("/api/jobs/daily_report/run", headers=manager).json()


def test_driver_assignment_rules(client, manager, vehicle):
    assert client.post("/api/driver-assignments", json={"driver_id": 1, "vehicle_id": vehicle["id"]}, headers=manager).status_code == 200
    d1 = [d for d in client.get("/api/driver-ops", headers=manager).json() if d["id"] == 1][0]
    assert d1["vehicle"] == vehicle["reg_no"]
    client.post("/api/driver-assignments", json={"driver_id": 2, "vehicle_id": vehicle["id"]}, headers=manager)   # same vehicle, new driver
    d1 = [d for d in client.get("/api/driver-ops", headers=manager).json() if d["id"] == 1][0]
    assert d1["vehicle"] is None
    assert client.post("/api/driver-assignments", json={"driver_id": 99999, "vehicle_id": vehicle["id"]}, headers=manager).status_code == 404


def test_cannot_assign_vehicle_in_maintenance(client, manager, vehicle):
    m = client.post("/api/maintenance", headers=manager, json={"vehicle_id": vehicle["id"], "category": "Engine Service", "scheduled_date": "2026-12-30"}).json()
    client.post(f"/api/maintenance/{m['id']}/start", headers=manager)
    assert client.post("/api/driver-assignments", json={"driver_id": 3, "vehicle_id": vehicle["id"]}, headers=manager).status_code == 400


def test_attendance(client, manager):
    assert client.post("/api/attendance", json={"driver_id": 4, "status": "Holiday"}, headers=manager).status_code == 400
    assert client.post("/api/attendance", json={"driver_id": 4, "status": "Present"}, headers=manager).status_code == 200
    assert [d for d in client.get("/api/driver-ops", headers=manager).json() if d["id"] == 4][0]["today"] == "Present"


def test_fuel_efficiency_maths(client, manager, vehicle):
    for day, odo, litres in [("2026-12-01", 1000, 50), ("2026-12-08", 1500, 40), ("2026-12-15", 2000, 40)]:
        r = client.post("/api/fuel", headers=manager, json={"vehicle_id": vehicle["id"], "log_date": day, "litres": litres, "cost": litres * 100, "odometer_km": odo})
        assert r.status_code == 200
    row = [p for p in client.get("/api/analytics", headers=manager).json()["fuel"]["per_vehicle"] if p["reg_no"] == vehicle["reg_no"]][0]
    assert row["km"] == 1000 and row["km_per_l"] == 12.5 and row["cost_per_km"] == 13.0   # 1000 km / 80 L, 13000 / 1000 km


def test_fuel_validation(client, manager, vehicle):
    bad = {"vehicle_id": vehicle["id"], "log_date": "2026-12-01", "litres": -5, "cost": 10, "odometer_km": 100}
    assert client.post("/api/fuel", json=bad, headers=manager).status_code == 400


def test_analytics_structure(client, manager):
    a = client.get("/api/analytics", headers=manager).json()
    assert {"fleet", "logistics", "maintenance", "fuel", "drivers"} <= set(a)
    assert 0 <= a["fleet"]["utilization_pct"] <= 100 and 0 <= a["logistics"]["completion_rate"] <= 100
    assert len(a["fuel"]["weekly"]) == 8


def test_reports_download(client, manager):
    for kind in ("fuel", "maintenance", "drivers", "fleet_utilization", "deliveries"):
        r = client.get(f"/api/reports/{kind}.csv", headers=manager)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "," in r.text.splitlines()[0]
    assert client.get("/api/reports/nope.csv", headers=manager).status_code == 404


def test_system_monitoring_and_security_headers(client, manager, dispatcher):
    s = client.get("/api/system", headers=manager)
    assert s.status_code == 200 and s.json()["indexes"] >= 8 and s.json()["rows"]["vehicles"] >= 6
    assert client.get("/api/system", headers=dispatcher).status_code == 403
    h = client.get("/health").headers
    assert h["x-content-type-options"] == "nosniff" and "x-process-time-ms" in h


def test_api_response_time(client, manager):
    start = time.perf_counter()
    for _ in range(20):
        assert client.get("/api/shipments", headers=manager).status_code == 200
    assert (time.perf_counter() - start) / 20 < 0.5          # average under 500 ms per call


def test_pages_are_served(client):
    for path in ("/", "/track/1", "/static/js/app.js", "/static/js/m3.js", "/static/js/m4.js", "/static/js/m5.js", "/static/css/style.css"):
        assert client.get(path).status_code == 200, path
