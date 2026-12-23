"""Live GPS simulator. Moves every 'In Transit' vehicle along its route.
Run in a second terminal:  python simulate.py"""
import json
import os
import time
import urllib.request

BASE = os.getenv("FLEETFLOW_URL", "http://127.0.0.1:8000")
STEP = 2.0      # % of the route per tick
DELAY = 2.0     # seconds between ticks


def call(path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json",
                                          **({"Authorization": "Bearer " + token} if token else {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


token = call("/api/login", {"username": "manager", "password": "manager123"})["token"]
print("Simulator logged in. Press Ctrl+C to stop.")
while True:
    try:
        moving = call("/api/shipments?status=In%20Transit,Delayed", token=token)
        if not moving:
            print("No In Transit shipments - press Start on a shipment in the browser.")
        for s in moving:
            new = min(100.0, (s["progress"] or 0) + STEP)
            call(f"/api/shipments/{s['id']}/location", {"progress": new}, token)
            print(f"Shipment #{s['id']} ({s['vehicle']}): {new:.0f}%")
    except Exception as e:
        print("Waiting for server...", e)
    time.sleep(DELAY)
