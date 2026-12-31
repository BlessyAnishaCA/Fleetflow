"""Role-based access control: ONE table that says which role may call which API.
First matching rule wins. A request that matches no rule is allowed for staff roles and denied for drivers.
Server-side checks in the endpoints (roles(...)) are a second layer on top of this table."""
import re

ADMIN = {"admin"}
MGR = {"admin", "manager"}                       # Administrator + Fleet Manager
STAFF = {"admin", "manager", "dispatcher"}
DRIVER = {"driver"}
ALL = STAFF | DRIVER

ROLE_LABEL = {"admin": "Administrator", "manager": "Fleet Manager", "dispatcher": "Dispatcher", "driver": "Driver"}

RULES = [
    (None, r"^/api/(me|meta|profile|settings|password/change|logout)$", ALL),
    (None, r"^/api/notifications(/.*)?$", ALL),
    (None, r"^/api/driver(/.*)?$", DRIVER),                                  # the driver portal
    (None, r"^/api/users(/.*)?$", ADMIN),                                     # accounts: Administrator only
    ({"GET"}, r"^/api/shipments/\d+$", ALL),                                  # drivers: own shipments only (checked in the endpoint)
    ({"POST"}, r"^/api/shipments/\d+/status$", ALL),
    ({"GET"}, r"^/api/shipments/\d+/history$", ALL),
    (None, r"^/api/(system|jobs)(/.*)?$", MGR),
    (None, r"^/api/(trips|availability|driver-ops|driver-assignments|attendance|activity)(/.*)?$", MGR),   # trip scheduling and driver assignment: not for Dispatchers
    ({"POST", "PUT"}, r"^/api/(vehicles|drivers|maintenance|fleet)(/.*)?$", MGR),
    (None, r"^/api/maintenance/\d+/(start|complete)$", MGR),
    (None, r"^/api/reports/(deliveries|fleet_utilization|shipment_history)\.(csv|xlsx|pdf)$", STAFF),
    (None, r"^/api/reports/.*", MGR),
    (None, r"^/api/.*", STAFF),                                               # everything else: staff only
]

# What each role can do, shown on the profile page and in the documentation
PERMISSIONS = {
    "admin": ["Monitor the whole platform (view only): fleet, shipments, routes, maintenance, analytics", "Create and delete user accounts and assign roles", "View system monitoring and download all reports"],
    "manager": ["Register vehicles and drivers, set fuel types", "Schedule, start and complete maintenance", "Run and download all reports", "View all analytics and system monitoring",
                "Everything a Dispatcher can do"],
    "dispatcher": ["Create shipments and change shipment status", "Log fuel and record inspections",
                   "Plan and recalculate routes, open each shipment's tracking page", "View fleet, maintenance, alerts and analytics (read only)", "Download delivery and fleet utilization reports"],
    "driver": ["See your assigned vehicle and your own shipments", "Start, deliver or report a delay on your own shipments", "Check in attendance, log fuel for your vehicle",
               "Submit pre-trip inspections", "Read your notifications, edit your profile and settings"],
}


# The Administrator monitors: reads everything, but the only changes allowed are accounts and their own settings
ADMIN_WRITES = r"^/api/(users|profile|settings|password/change|logout|notifications|alerts)(/.*)?$"


def allowed(role, method, path):
    if role == "admin" and method not in ("GET", "HEAD", "OPTIONS") and not re.match(ADMIN_WRITES, path):
        return False
    for methods, pattern, roles in RULES:
        if (methods is None or method in methods) and re.match(pattern, path):
            return role in roles
    return role != "driver"
