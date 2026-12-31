"""Simple load test: many users call the API at the same time.
Usage:  python scripts/load_test.py [base_url] [users] [requests_per_user]"""
import json
import statistics
import sys
import threading
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
USERS = int(sys.argv[2]) if len(sys.argv) > 2 else 20
CALLS = int(sys.argv[3]) if len(sys.argv) > 3 else 25


def call(path, body=None, token=None):
    req = urllib.request.Request(BASE + path, method="POST" if body else "GET", data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


token = call("/api/login", {"username": "manager", "password": "manager123"})["token"]
times, errors, lock = [], [], threading.Lock()


def worker():
    for path in ["/api/shipments", "/api/dashboard", "/api/analytics", "/api/vehicles"] * (CALLS // 4 + 1):
        t = time.perf_counter()
        try:
            call(path, token=token)
            with lock:
                times.append((time.perf_counter() - t) * 1000)
        except Exception as e:
            with lock:
                errors.append(str(e))


start = time.perf_counter()
threads = [threading.Thread(target=worker) for _ in range(USERS)]
[t.start() for t in threads]
[t.join() for t in threads]
total = time.perf_counter() - start
times.sort()
print(f"{USERS} concurrent users, {len(times)} successful requests, {len(errors)} errors in {total:.1f}s")
print(f"throughput: {len(times) / total:.0f} requests/s | avg {statistics.mean(times):.0f} ms | median {statistics.median(times):.0f} ms | p95 {times[int(len(times) * .95) - 1]:.0f} ms")
