# FleetFlow – Fleet Management & Logistics Tracking Platform

Track shipments live, plan routes, schedule trips and maintenance, manage drivers, and watch fleet analytics, all in one web app.
Built with **FastAPI, SQLite, Celery/Redis, Leaflet and Chart.js**. Ships with automated tests, a Docker setup and CI.

## Features
| Milestone | Features |
|---|---|
| 1 | Login with roles (admin / manager / dispatcher), dashboard, vehicle registration, driver and user management |
| 2 | Shipments, tracking page in a new tab, route options, traffic-aware ETA, live GPS over WebSocket, trip scheduling (Administrator / Fleet Manager), route optimisation |
| 3 | Maintenance scheduling and health scores, driver assignment and attendance, alerts, fuel analytics, analytics dashboards, CSV reports, Celery background jobs |
| 5 | Four roles incl. Driver portal, profile / settings / password management, Delayed status, Fastest / Traffic Avoidance / Fuel Efficient routes, route recalculation, shipment history, notifications (in-app, email, SMS, push), inspections, fuel type and assigned driver on vehicles, ETA analytics, three dashboards, PDF and Excel export |
| 4 | 80+ automated tests, GitHub Actions CI, Docker and Docker Compose, one-click cloud deploy (Render), mobile-friendly UI, gzip, database indexes, health check, system monitoring page, load test |

Demo logins: `admin / admin123` (Administrator), `manager / manager123` (Fleet Manager), `dispatcher / dispatcher123` (Dispatcher),
`rajesh / driver123` (Driver; also suresh, anita, imran). Each role sees only its own pages: see [docs/REQUIREMENTS_COVERAGE.md](docs/REQUIREMENTS_COVERAGE.md).

## Run locally (Windows)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app
```
Open http://127.0.0.1:8000. For moving vehicles, run `python simulate.py` in a second terminal (venv activated).

## Run the tests
```
pip install -r requirements-dev.txt
pytest -q
```

## Run with Docker (full stack: app + Redis + Celery worker + beat)
```
docker compose up --build
docker compose --profile sim up        # optional: also start the GPS simulator
```

## Deploy to the cloud
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Short version: push to GitHub, then on Render choose **New > Blueprint** and select this repo.

## Load test
```
python scripts/load_test.py http://127.0.0.1:8000 20 24
```

## Project layout
```
app/        main.py (API) · m3.py (maintenance, drivers, fuel, analytics) · m4.py (health, monitoring)
            jobs.py + celery_app.py (background jobs) · db.py · geo.py
static/     index.html, tracking.html, css/, js/ (app.js, m3.js, m4.js, tracking.js)
tests/      automated tests        scripts/  load test        docs/  documentation
Dockerfile · docker-compose.yml · render.yaml · .github/workflows/ci.yml
```
Full documentation: [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md)
