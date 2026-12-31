# FleetFlow – Project Documentation

## 1. Overview
FleetFlow is a centralized fleet management and logistics tracking platform. It lets an organization register vehicles and drivers, create and track shipments in real time, plan and optimise routes, schedule trips and maintenance, monitor fuel use, and view analytics and reports.

## 2. Architecture
```
Browser (HTML / CSS / JavaScript, Leaflet maps, Chart.js)
   │  HTTP (REST)                │  WebSocket (live GPS)
   ▼                             ▼
FastAPI application  (app/main.py, m3.py, m4.py)
   │                    │
   ▼                    ▼
SQLite database     Background jobs (app/jobs.py)
(fleetflow_m2.db)   run by Celery + Redis, or a built-in scheduler
```
`simulate.py` acts as a GPS device and posts vehicle progress to the API.

## 3. Modules
| Module | What it does | Where |
|---|---|---|
| User management | Token login, roles (admin, manager, dispatcher), add users | main.py, Users page |
| Fleet management | Register vehicles, status monitoring | Fleet Management page |
| Shipment tracking | Create shipments, status flow Created → Assigned → In Transit → Delivered/Cancelled, tracking page per shipment | Shipments, tracking.html |
| Route optimisation | Shortest and alternative routes, traffic-aware ETA, nearest-stop ordering of pickups and deliveries | geo.py, Route Planner |
| Live GPS | WebSocket pushes vehicle position and progress | /ws/tracking/{id}, simulate.py |
| Trip scheduling | Assign shipment + vehicle + driver + time window | Trip Scheduling page |
| Maintenance | Schedule services, start / complete, history, health score | Maintenance page |
| Driver management | Assignment, attendance, activity log, performance score | Driver Assignment page |
| Alerts | Overdue / due-soon maintenance, delayed shipments, driver assignments | Alerts page |
| Fuel monitoring | Fill-up log, km per litre, cost per km, weekly consumption | Fuel Monitoring page |
| Analytics and reports | Six dashboards, five CSV reports | Analytics, Reports & Jobs |
| Background jobs | maintenance_check, delay_check, daily_report | jobs.py, celery_app.py |
| System monitoring | Uptime, response times, table sizes, environment | System Monitoring page, /api/system |

## 4. Database tables
users, vehicles, drivers, shipments, trips (Milestones 1–2); maintenance, fuel_logs, driver_assignments, attendance, activity_log, alerts, job_runs (Milestone 3). Milestone 4 adds eight indexes on frequently filtered columns (shipment status, vehicle ids, dates).

## 5. Key calculations
- **Distance:** haversine (great-circle) distance × road factor (1.18 shortest, 1.30 alternative).
- **ETA:** departure time + route time × (1 + traffic factor). Factors: normal 0%, moderate 20%, heavy 45%, accident 70%.
- **Vehicle health score:** 100 − 30 per overdue service − 10 per service due within 7 days.
- **Driver score:** 50% attendance rate (30 days) + 50% trips completed (4 trips = full marks).
- **Fuel efficiency:** distance driven (odometer difference) ÷ litres used (first fill-up excluded). Cost per km = total fuel cost ÷ distance.
- **Fleet utilization:** vehicles with an active shipment ÷ total vehicles.

## 6. API summary
Interactive documentation is generated automatically at `/docs`. Main groups: `/api/login`, `/api/shipments`, `/api/trips`, `/api/vehicles`, `/api/drivers`, `/api/users`, `/api/maintenance`, `/api/fuel`, `/api/driver-ops`, `/api/driver-assignments`, `/api/attendance`, `/api/alerts`, `/api/jobs`, `/api/analytics`, `/api/reports/{kind}.csv`, `/api/system`, `/health`, `/ws/tracking/{id}`.

## 7. Testing and validation
- 81 automated tests (`pytest`) cover login and roles, shipment lifecycle, route options, ETA with traffic, trip rules, route optimisation order, WebSocket updates, maintenance rules, driver assignment, fuel maths, alert de-duplication, analytics, reports, system endpoint, security headers and response time.
- Tests run on a temporary database, so real data is never touched.
- GitHub Actions runs the tests and a Docker build on every push.
- `scripts/load_test.py` simulates many concurrent users. Sample result on a development laptop: 20 users, 560 requests, 0 errors, average 66 ms, 95th percentile 135 ms.

## 8. Performance and optimisation
Gzip compression, eight database indexes, SQLite WAL mode with a busy timeout, response-time monitoring middleware, charts library bundled locally, responsive layout with a mobile menu.

## 9. Deployment
See `DEPLOYMENT.md`. Container image: `Dockerfile`. Full stack: `docker-compose.yml`. Cloud: `render.yaml`.

## 10. Known limitations and future work
- GPS positions, traffic and routes are simulated; real GPS devices and a maps/traffic API would replace them.
- SQLite is used for simplicity; PostgreSQL is recommended for production scale.
- Login uses simple tokens and SHA-256 hashing; production should use JWT with expiry and bcrypt.
- Email, SMS and push notifications are not implemented (in-app alerts only). PDF/Excel export is not implemented (CSV only).

## 11. Roles, security and notifications (final milestone)
- **Roles:** Administrator, Fleet Manager, Dispatcher, Driver. One rule table (`app/rbac.py`) decides which role may call which API; the browser menu mirrors it. See `REQUIREMENTS_COVERAGE.md` for the full matrix.
- **Drivers** log in to a personal dashboard (own vehicle, own shipments, check-in, fuel, pre-trip inspection). The server blocks them from every other API and from other drivers' shipments.
- **Passwords** are salted PBKDF2-SHA256; each user changes only their own password (the Administrator cannot reset it); sessions expire after 12 hours.
- **History and notifications** use an outbox pattern: database triggers record every status, route, assignment and alert change; `app/notify.py` turns those events into notifications for the right roles and channels. Email and SMS need SMTP / Twilio settings, otherwise they run in demo mode.
- **Delays:** a job marks In Transit shipments past their ETA as Delayed, recalculates the best route for current traffic, and raises an alert.
