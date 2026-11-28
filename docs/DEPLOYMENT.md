# Deployment

Use `docker compose up --build -d --wait` after running the setup script. Access the application at [the local gateway](http://127.0.0.1:8080). Alembic runs before the API starts. Named volumes persist PostgreSQL, Redis and model artifacts. Use `docker compose stop` to keep volumes when stopping the stack.

For hosted deployment, build the two included images and configure the API, worker and replay processes with private PostgreSQL and Redis endpoints. Put the Next.js frontend and API on one browser origin. Terminate HTTPS at a reverse proxy. Route `/api`, `/ws` and readiness checks to FastAPI. Configure explicit `APP_ORIGINS`, `APP_ENV=production`, `DEMO_MODE=false` and a controlled onboarding path. Use distinct migration and runtime database credentials with scoped privileges in a hosted environment. No hosted environment was provisioned. The example retention and session-secret settings are reserved. The current local session store uses opaque hashed tokens and does not expire telemetry automatically.

For GeoIP, mount a licensed MaxMind-compatible country database read-only and set `GEOIP_DATABASE_PATH` in the API service environment. The map uses Natural Earth geometry via World Atlas.
