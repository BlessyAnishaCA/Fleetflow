# FleetFlow – Logistics OS (Milestones 1 & 2)

Fleet and shipment tracking web app built with **FastAPI + SQLite + Leaflet**.

## Features
- Login with roles (admin / manager / dispatcher)
- Sidebar dashboard with live KPIs and fleet map
- Shipment management; click a shipment to open its **tracking page in a new tab**
- Tracking page: route options (shortest / alternative), traffic-aware ETA, save ETA, **live vehicle location** over WebSockets
- Trip scheduling (shipment + vehicle + driver + time window)
- Route planner: optimises pickup/delivery order and shows distance saved
- Fleet, driver and user management
- GPS simulator (`simulate.py`) and auto-generated API docs at `/docs`

## Milestone 3 features
- **Maintenance:** schedule services (oil change, tires, engine, brakes, inspection), start/complete them, service history and a vehicle health score
- **Driver assignment:** assign drivers to vehicles, mark attendance, activity log and performance score
- **Alerts:** automatic maintenance due/overdue, delayed shipment and driver assignment alerts (bell badge in the sidebar)
- **Analytics:** fleet utilization, delivery completion, route and traffic usage, maintenance cost, driver scores
- **Fuel monitoring:** fill-up log, km per litre, cost per km, weekly consumption charts
- **Reports:** CSV downloads (open in Excel) for fleet utilization, fuel, maintenance, drivers and deliveries
- **Background jobs:** `app/jobs.py` holds the jobs, `app/celery_app.py` runs them with Celery + Redis. Without Redis a built-in scheduler runs the same jobs every 60 seconds.

### Optional: run with Celery (needs Redis)
```
docker run -p 6379:6379 redis            # or install Redis / Memurai on Windows
set FLEETFLOW_USE_CELERY=1                # PowerShell: $env:FLEETFLOW_USE_CELERY="1"
uvicorn app.main:app --reload --reload-dir app
celery -A app.celery_app worker --pool=solo --loglevel=info
celery -A app.celery_app beat --loglevel=info
```

## Run it (Windows)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app
```
Open http://127.0.0.1:8000 – login `admin / admin123` (also `manager / manager123`, `dispatcher / dispatcher123`).

In a second terminal (activate the venv first):
```
python simulate.py
```

## Demo steps
1. Shipments → create a shipment with a vehicle → set status to **In Transit**.
2. Click the shipment row → tracking opens in a new tab.
3. With `simulate.py` running, the truck moves and progress increases.
4. Route Planner → choose a vehicle → **Optimize route**.
5. Open `/docs` to test every API endpoint.

To reset demo data: stop the server and delete `fleetflow_m2.db`.
