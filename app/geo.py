"""Geography + route maths. No external map API needed: routes are simulated
from real city coordinates, so the demo works offline (except the map tiles)."""
import math

CITIES = {
    "Kolkata": (22.5726, 88.3639, "West Bengal"), "Chennai": (13.0827, 80.2707, "Tamil Nadu"),
    "Kochi": (9.9312, 76.2673, "Kerala"), "Thiruvananthapuram": (8.5241, 76.9366, "Kerala"),
    "Kollam": (8.8932, 76.6141, "Kerala"), "Nashik": (19.9975, 73.7898, "Maharashtra"),
    "Mumbai": (19.0760, 72.8777, "Maharashtra"), "Pune": (18.5204, 73.8567, "Maharashtra"),
    "Bengaluru": (12.9716, 77.5946, "Karnataka"), "Mysuru": (12.2958, 76.6394, "Karnataka"),
    "Mangaluru": (12.9141, 74.8560, "Karnataka"), "Hyderabad": (17.3850, 78.4867, "Telangana"),
    "Coimbatore": (11.0168, 76.9558, "Tamil Nadu"), "Madurai": (9.9252, 78.1198, "Tamil Nadu"),
    "Visakhapatnam": (17.6868, 83.2185, "Andhra Pradesh"), "Delhi": (28.6139, 77.2090, "Delhi"),
    "Ahmedabad": (23.0225, 72.5714, "Gujarat"), "Jaipur": (26.9124, 75.7873, "Rajasthan"),
}


def location_names():
    return [f"{c}, {v[2]}" for c, v in CITIES.items()]


def coords(name: str):
    city = name.split(",")[0].strip()
    if city not in CITIES:
        raise ValueError(f"Unknown location: {name}")
    return CITIES[city][0], CITIES[city][1]


def haversine(a, b):
    r = 6371.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _path(a, b, bow, n=60):
    dy, dx = b[0] - a[0], b[1] - a[1]
    pts = []
    for i in range(n + 1):
        t = i / n
        s = math.sin(math.pi * t) * bow
        pts.append([round(a[0] + dy * t - dx * s, 5), round(a[1] + dx * t + dy * s, 5)])
    return pts


TRAFFIC = {
    "normal": {"label": "Normal Traffic", "extra": 0.0},
    "moderate": {"label": "Moderate Traffic", "extra": 0.2},
    "heavy": {"label": "Heavy Traffic", "extra": 0.45},
    "accident": {"label": "Accident / Road Block", "extra": 0.7},
}
# key, name, road factor, average km/h, how much traffic slows it (1 = fully), km per litre, curve of drawn path
ROUTE_TYPES = [
    ("shortest", "Shortest Route", 1.18, 80, 1.0, 10.0, 0.03),
    ("fastest", "Fastest Route", 1.24, 95, 1.0, 8.5, -0.06),
    ("avoid", "Traffic Avoidance Route", 1.35, 85, 0.25, 9.5, 0.13),
    ("fuel", "Fuel Efficient Route", 1.22, 65, 1.0, 12.0, -0.13),
]


def route_options(origin: str, destination: str):
    a, b = coords(origin), coords(destination)
    straight = haversine(a, b)
    out = []
    for key, name, factor, speed, sens, kmpl, bow in ROUTE_TYPES:
        km = straight * factor
        out.append({"key": key, "name": name, "distance_km": round(km, 2), "duration_min": round(km / speed * 60),
                    "traffic_sensitivity": sens, "fuel_l": round(km / kmpl, 1), "path": _path(a, b, bow)})
    return out


def position_at(path, progress):
    progress = max(0.0, min(100.0, progress))
    idx = progress / 100 * (len(path) - 1)
    i = int(idx)
    if i >= len(path) - 1:
        return path[-1][0], path[-1][1]
    f = idx - i
    return (path[i][0] + (path[i + 1][0] - path[i][0]) * f,
            path[i][1] + (path[i + 1][1] - path[i][1]) * f)
