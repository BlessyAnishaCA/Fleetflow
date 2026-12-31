# Requirements Coverage

Every item of the FleetFlow module list and where it is implemented.
Status: **Done** = working in the app and covered by automated tests. **Done (demo mode)** = works, with an honest limitation noted.

## Roles and what each can do
| Capability | Administrator | Fleet Manager | Dispatcher | Driver |
|---|---|---|---|---|
| Create / delete user accounts, assign roles | ✅ | | | |
| Register vehicles and drivers, set fuel type | view | ✅ | | |
| Schedule / start / complete maintenance | view | ✅ | view | own vehicle (view) |
| Run all reports, system monitoring | ✅ | ✅ | | |
| Run background jobs | | ✅ | | |
| Analytics dashboards | Fleet, Logistics, Admin | Fleet, Logistics, Admin | Fleet, Logistics | |
| Create shipments, change shipment status | view | ✅ | ✅ | start / deliver / report delay on **own** shipments |
| Trip scheduling, driver management, driver assignment, attendance, Live GPS Tracking page | view | ✅ | | check in for **own** attendance |
| Log fuel, record inspections | view | ✅ | ✅ | log fuel, pre-trip inspection for **own** vehicle |
| Route planner, recalculate route, shipment tracking page | view | ✅ | ✅ | view own shipment tracking |
| Delivery and fleet-utilization reports | ✅ | ✅ | ✅ | |
| Profile, account settings, change password, notifications | ✅ | ✅ | ✅ | ✅ |

The rules live in one table, `app/rbac.py`, and are enforced on the server for every API call (a second check sits inside the endpoints).
The menu in the browser shows only the pages a role may use. `tests/test_roles_and_final.py` checks the matrix.

## 1. User management
| Item | Status | Where |
|---|---|---|
| Admin authentication | Done | `POST /api/login`, salted PBKDF2 passwords, 12-hour sessions, logout |
| Driver authentication | Done | Driver role: logins linked to a driver record (demo: rajesh, suresh, anita, imran / driver123) |
| Role-based access control | Done | `app/rbac.py` + middleware |
| Profile management | Done | My Profile page, `GET/PUT /api/profile` |
| Account settings | Done | Account Settings page, notification channel preferences |
| Password management | Done | Change password (verifies old one), minimum length; an Administrator cannot change another user's password |
| Roles: Administrator, Fleet Manager, Driver, Dispatcher | Done | |

## 2. Fleet management
| Vehicle registration, monitoring, assignment, trips, utilization, availability | Done | Fleet Management, Driver Assignment, Trip Scheduling pages |
|---|---|---|
| Vehicle information: ID, registration, type, capacity, **fuel type**, **assigned driver**, status | Done | Fleet Management table (`GET /api/fleet`) |

## 3. Shipment tracking
| Real-time tracking, delivery status updates, ETA monitoring, delivery progress | Done | Tracking page, WebSocket |
|---|---|---|
| Shipment history | Done | Timeline on the tracking page, `shipment_history` table filled by database triggers, history report |
| Shipment alerts | Done | Alerts page + notifications |
| Statuses: Created, Assigned, In Transit, **Delayed**, Delivered, Cancelled | Done | Delayed is set by the delay job or by a driver / dispatcher; the shipment keeps moving and can resume |

## 4. Route optimization
| Route generation, GPS integration (simulated), distance optimization, travel time estimation | Done | `app/geo.py`, Route Planner |
|---|---|---|
| Traffic-aware routing | Done | Traffic factor on ETA (simulated conditions) |
| Route recalculation | Done | "Recalculate best route" button + automatic when a shipment becomes Delayed |
| Shortest, Fastest, Traffic Avoidance, Fuel Efficient routes | Done | Four route types with distance, time and estimated fuel |

## 5. Vehicle maintenance
| Scheduling, service history, alerts, health reports, reminders | Done | Maintenance page, background job |
|---|---|---|
| Inspection tracking | Done | Inspections page; drivers submit pre-trip inspections; a failed check books the matching service automatically |

## 6. Driver management: Done
Registration, trip assignments, performance, attendance (drivers check in themselves), activity logs, analytics.

## 7. Analytics dashboards
| Fleet dashboard (active vehicles, utilization, status, fuel, maintenance schedule) | Done | Analytics > Fleet |
|---|---|---|
| Logistics dashboard (active shipments, status, route performance, **ETA analytics**, completion) | Done | Analytics > Logistics: on-time rate, ETA accuracy, planned vs actual |
| Admin dashboard (fleet, driver reports, operations, shipments, maintenance analytics, system monitoring) | Done | Analytics > Admin + System Monitoring page |

## 8. Notifications
| Maintenance alerts, delivery notifications, driver assignment alerts, shipment status updates, route change alerts | Done | Events raised by database triggers, sent by `app/notify.py` to the right roles |
|---|---|---|
| In-app | Done | Notifications page with unread badge |
| Push | Done | Browser pop-ups while FleetFlow is open (not a mobile push service) |
| Email | Done (demo mode) | Real email when `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` are set; otherwise recorded as "email (demo)" |
| SMS | Done (demo mode) | Real SMS through Twilio when `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM` are set; otherwise "sms (demo)". Not tested against the live services |

## 9. Reports and export
| Fleet utilization, fuel, driver performance, delivery performance, maintenance (+ shipment history) | Done | Reports page |
|---|---|---|
| PDF export | Done | `.pdf` for every report |
| Excel export | Done | real `.xlsx` for every report (CSV also available) |

## Known differences from the original brief
Plain JavaScript instead of React, session tokens instead of JWT, SQLite instead of PostgreSQL (no Alembic), Leaflet / OpenStreetMap instead of Google Maps, simulated GPS and traffic. Mobile push (a phone notification service) is not included.
