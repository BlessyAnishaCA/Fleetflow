# Deployment Guide

## Option 1 – Render (recommended, free tier, no local Docker needed)
1. Push the project to GitHub (the repo must contain `Dockerfile` and `render.yaml`).
2. Create a free account at https://render.com and connect your GitHub.
3. Click **New > Blueprint**, select the FleetFlow repository, then **Apply**.
4. Render builds the Docker image and starts the app. The public URL (like `https://fleetflow-xxxx.onrender.com`) is shown on the service page.
5. Open `<your-url>/health` – it should return `{"status":"ok"}`. Then open the URL and log in with `admin / admin123`.

Notes
- On the free plan the service sleeps after a period without traffic; the first request afterwards can take around a minute. Open the site a few minutes before a demo.
- The free plan has no persistent disk, so the database resets when the service restarts. Demo data is re-created automatically. For permanent data use a paid disk or PostgreSQL.
- Redis is not included on the free plan, so background jobs run with the built-in scheduler (same jobs as Celery).
- Live GPS (WebSocket) works over `wss://` automatically. Run the simulator against the public URL with:
  `set FLEETFLOW_URL=https://your-url.onrender.com` then `python simulate.py` (PowerShell: `$env:FLEETFLOW_URL="https://..."`).
- Change the default demo passwords before using real data (Account Settings, or Administrator reset).
- Optional real email: add `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` as environment variables in the Render dashboard. Optional real SMS: `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM`.

## Option 2 – Docker Compose on any server or VM (AWS EC2 / Azure VM)
```
git clone <your-repo-url> && cd <repo>
docker compose up -d --build
```
Opens on port 8000 with Redis, a Celery worker and Celery beat. Put Nginx or a cloud load balancer in front for HTTPS.

## Option 3 – Azure Container Apps (outline)
```
az login
az containerapp up --name fleetflow --source . --ingress external --target-port 8000
```
## Option 4 – AWS (outline)
Build and push the image to Amazon ECR, then run it on **AWS App Runner** (port 8000, health check path `/health`).

## Production checklist
- HTTPS (handled by Render / the cloud load balancer)
- Health check path `/health`
- Environment variables: `FLEETFLOW_DB` (database path), `FLEETFLOW_USE_CELERY=1` and `CELERY_BROKER_URL` when Redis is available
- Container runs as a non-root user; security headers and gzip are enabled
- CI runs the test suite and a Docker build on every push (`.github/workflows/ci.yml`)
