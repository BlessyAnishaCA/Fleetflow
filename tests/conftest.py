import os
import tempfile
import uuid

# Use a throw-away database so tests never touch real data. Must be set before the app is imported.
os.environ["FLEETFLOW_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _login(client, user, pw):
    r = client.post("/api/login", json={"username": user, "password": pw})
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def admin(client):
    return _login(client, "admin", "admin123")


@pytest.fixture(scope="session")
def manager(client):
    return _login(client, "manager", "manager123")


@pytest.fixture(scope="session")
def dispatcher(client):
    return _login(client, "dispatcher", "dispatcher123")


@pytest.fixture()
def vehicle(client, manager):
    """A brand-new vehicle so each test works on its own data."""
    reg = "TST-" + uuid.uuid4().hex[:6].upper()
    r = client.post("/api/vehicles", json={"reg_no": reg, "type": "Truck", "capacity_kg": 5000}, headers=manager)
    assert r.status_code == 200, r.text
    return r.json()


def make_shipment(client, headers, vehicle_id=None, origin="Kochi, Kerala", destination="Chennai, Tamil Nadu"):
    r = client.post("/api/shipments", headers=headers, json={
        "customer": "Test Co", "receiver": "Test Shop", "origin": origin, "destination": destination,
        "vehicle_id": vehicle_id, "pickup_time": "2026-12-20T09:00"})
    assert r.status_code == 200, r.text
    return r.json()
