"""Milestones 1 and 2: authentication, roles, shipments, routes, ETA, trips, optimisation, live GPS."""
from datetime import datetime

from conftest import make_shipment


def test_health_is_public(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_login_success_and_failure(client):
    ok = client.post("/api/login", json={"username": "admin", "password": "admin123"})
    assert ok.status_code == 200 and ok.json()["token"]
    bad = client.post("/api/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401


def test_protected_endpoint_needs_token(client):
    assert client.get("/api/shipments").status_code == 401


def test_role_based_access(client, dispatcher, manager, admin):
    new_user = {"username": "x1", "password": "p", "full_name": "X", "role": "dispatcher"}
    assert client.post("/api/users", json=new_user, headers=dispatcher).status_code == 403
    assert client.post("/api/users", json=new_user, headers=manager).status_code == 403
    assert client.get("/api/users", headers=admin).status_code == 200
    assert client.post("/api/vehicles", json={"reg_no": "NOPE-1", "type": "Van", "capacity_kg": 1}, headers=dispatcher).status_code == 403


def test_dashboard_and_seed_data(client, manager):
    d = client.get("/api/dashboard", headers=manager).json()
    assert d["shipments"] >= 6 and d["vehicles"] >= 6
    assert len(client.get("/api/drivers", headers=manager).json()) >= 4


def test_duplicate_vehicle_rejected(client, manager, vehicle):
    r = client.post("/api/vehicles", json={"reg_no": vehicle["reg_no"], "type": "Van", "capacity_kg": 1}, headers=manager)
    assert r.status_code == 400


def test_shipment_validation(client, manager):
    same = {"customer": "a", "receiver": "b", "origin": "Kochi, Kerala", "destination": "Kochi, Kerala", "pickup_time": "2026-12-20T09:00"}
    assert client.post("/api/shipments", json=same, headers=manager).status_code == 400
    unknown = dict(same, destination="Atlantis, Sea")
    assert client.post("/api/shipments", json=unknown, headers=manager).status_code == 400
    assert client.get("/api/shipments/999999", headers=manager).status_code == 404


def test_cannot_start_shipment_without_vehicle(client, manager):
    s = make_shipment(client, manager)
    assert s["status"] == "Created"
    assert client.post(f"/api/shipments/{s['id']}/status", json={"status": "In Transit"}, headers=manager).status_code == 400


def test_full_shipment_lifecycle(client, manager, vehicle):
    s = make_shipment(client, manager, vehicle["id"])
    assert s["status"] == "Assigned"
    sid = s["id"]
    assert client.post(f"/api/shipments/{sid}/status", json={"status": "In Transit"}, headers=manager).json()["status"] == "In Transit"
    veh = [v for v in client.get("/api/vehicles", headers=manager).json() if v["id"] == vehicle["id"]][0]
    assert veh["status"] == "On Trip"
    r = client.post(f"/api/shipments/{sid}/location", json={"progress": 50}, headers=manager).json()
    assert 49 <= r["progress"] <= 51 and r["lat"]
    done = client.post(f"/api/shipments/{sid}/location", json={"progress": 100}, headers=manager).json()
    assert done["status"] == "Delivered"
    veh = [v for v in client.get("/api/vehicles", headers=manager).json() if v["id"] == vehicle["id"]][0]
    assert veh["status"] == "Available"


def test_location_update_needs_in_transit(client, manager, vehicle):
    s = make_shipment(client, manager, vehicle["id"])
    assert client.post(f"/api/shipments/{s['id']}/location", json={"progress": 10}, headers=manager).status_code == 400


def test_route_options(client, manager):
    s = make_shipment(client, manager)
    d = client.get(f"/api/shipments/{s['id']}", headers=manager).json()
    by = {o["key"]: o for o in d["options"]}
    assert set(by) == {"shortest", "fastest", "avoid", "fuel"}
    assert by["shortest"]["distance_km"] == min(o["distance_km"] for o in by.values())      # shortest = least distance
    assert by["fastest"]["duration_min"] == min(o["duration_min"] for o in by.values())     # fastest = least time
    assert by["fuel"]["fuel_l"] == min(o["fuel_l"] for o in by.values())                    # fuel efficient = least fuel
    assert by["avoid"]["traffic_sensitivity"] < 1 and len(by["shortest"]["path"]) > 10
    assert set(d["traffic_table"]) == {"normal", "moderate", "heavy", "accident"}


def test_heavy_traffic_delays_eta(client, manager):
    s = make_shipment(client, manager)
    body = {"route": "shortest", "departure": "2026-12-20T09:00"}
    normal = client.post(f"/api/shipments/{s['id']}/eta", json=dict(body, traffic="normal"), headers=manager).json()
    heavy = client.post(f"/api/shipments/{s['id']}/eta", json=dict(body, traffic="heavy"), headers=manager).json()
    assert datetime.fromisoformat(heavy["eta"]) > datetime.fromisoformat(normal["eta"])
    assert client.post(f"/api/shipments/{s['id']}/eta", json=dict(body, traffic="flood"), headers=manager).status_code == 400


def test_trip_scheduling(client, manager, vehicle):
    s = make_shipment(client, manager)
    t = {"shipment_id": s["id"], "vehicle_id": vehicle["id"], "driver_id": 1, "start_time": "2026-12-20T09:00", "end_time": "2026-12-20T18:00"}
    r = client.post("/api/trips", json=t, headers=manager)
    assert r.status_code == 200 and r.json()["code"].startswith("TRP-")
    assert client.get(f"/api/shipments/{s['id']}", headers=manager).json()["status"] == "Assigned"
    assert client.post("/api/trips", json=t, headers=manager).status_code == 400       # already assigned
    s2 = make_shipment(client, manager)
    bad = dict(t, shipment_id=s2["id"], end_time="2026-12-20T08:00")
    assert client.post("/api/trips", json=bad, headers=manager).status_code == 400     # end before start


def test_route_optimisation_orders_pickup_before_delivery(client, manager, vehicle):
    a = make_shipment(client, manager, vehicle["id"], "Kochi, Kerala", "Thiruvananthapuram, Kerala")
    b = make_shipment(client, manager, vehicle["id"], "Kollam, Kerala", "Chennai, Tamil Nadu")
    r = client.get(f"/api/vehicles/{vehicle['id']}/optimize", headers=manager).json()
    assert len(r["stops"]) == 4 and r["total_km"] > 0 and r["saved_km"] >= 0
    for sid in (a["id"], b["id"]):
        order = {s["type"]: i for i, s in enumerate(r["stops"]) if s["shipment_id"] == sid}
        assert order["Pickup"] < order["Delivery"]


def test_optimise_without_shipments_is_404(client, manager, vehicle):
    assert client.get(f"/api/vehicles/{vehicle['id']}/optimize", headers=manager).status_code == 404


def test_websocket_receives_live_location(client, manager, vehicle):
    s = make_shipment(client, manager, vehicle["id"])
    client.post(f"/api/shipments/{s['id']}/status", json={"status": "In Transit"}, headers=manager)
    with client.websocket_connect(f"/ws/tracking/{s['id']}") as ws:
        client.post(f"/api/shipments/{s['id']}/location", json={"progress": 40}, headers=manager)
        msg = ws.receive_json()
    assert msg["id"] == s["id"] and 39 <= msg["progress"] <= 41


def test_admin_is_view_only_for_operations(client, admin):
    for path in ["/api/dashboard", "/api/shipments", "/api/vehicles", "/api/drivers", "/api/users", "/api/system"]:
        assert client.get(path, headers=admin).status_code == 200
    for path in ["/api/shipments", "/api/vehicles", "/api/drivers", "/api/trips", "/api/maintenance", "/api/fuel", "/api/driver-assignments"]:
        assert client.post(path, json={}, headers=admin).status_code == 403


def test_demo_driver_login(client):
    r = client.post("/api/login", json={"username": "driver", "password": "driver123"})
    assert r.status_code == 200
    h = {"Authorization": "Bearer " + r.json()["token"]}
    assert client.get("/api/driver/me", headers=h).status_code == 200
