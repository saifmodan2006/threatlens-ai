# Deployment

Use `docker compose up --build -d --wait` after running the setup script. Access the application at [the local gateway](http://127.0.0.1:8080). Alembic runs before the API starts. Named volumes persist PostgreSQL, Redis and model artifacts. Use `docker compose stop` to keep volumes when stopping the stack.

For a private production workspace, deploy the included images with private PostgreSQL and Redis endpoints. Put Next.js and FastAPI on one HTTPS origin. Run the worker, replay and maintenance processes separately. Set explicit `APP_ORIGINS`, `APP_ENV=production`, `DEMO_MODE=false` and a controlled onboarding path. Use distinct migration and runtime database credentials with scoped privileges in a hosted environment.

## Public synthetic demonstration

On an authorized host, use fresh volumes under a separate Compose project. Point the demo DNS record at the host and expose TCP 80 and 443 only. Install Docker with Compose support for `!override`. Generate a separate environment file and set its `PUBLIC_DEMO_DOMAIN` to the assigned DNS name.

```sh
python scripts/setup.py --env-file .env.public-demo
# Set PUBLIC_DEMO_DOMAIN in .env.public-demo before starting the stack.
docker compose --env-file .env.public-demo -p threatlens-public -f docker-compose.yml -f compose.public-demo.yml config --quiet
docker compose --env-file .env.public-demo -p threatlens-public -f docker-compose.yml -f compose.public-demo.yml up --build -d --wait
```

Caddy requests and renews the certificate and redirects HTTP to HTTPS. Only the gateway joins the external network. PostgreSQL, Redis, API and processing services join an internal network and publish no host ports. The override caps container memory and CPU and puts a no-eviction memory limit on Redis. Real account creation, login, file upload, API ingestion, replay uploads and external AI or notifications are disabled in public mode. Demo workspaces can browse stored synthetic evidence, acknowledge findings and generate reports. The API enforces a one-hour secure session, a 256 KiB request limit, 150 authenticated API requests per account per minute, and global ceilings of 60 new workspaces per hour and 2,000 for the dataset's lifetime. Rotate or archive the isolated public environment deliberately when nearing its capacity.

After deployment, verify the valid certificate, HTTP redirect, lack of exposed database and queue ports, blocked registration and upload, working demo sign-in, 720 stored synthetic events, an evidence view and a downloadable report. Do not reuse a private volume, credentials, licensed dataset, provider keys or logs for the public deployment.

```sh
python scripts/verify_public_demo.py https://YOUR-DEMO-HOST --http http://YOUR-DEMO-HOST
```

## Hosting costs and constraints

Provider information checked November 28, 2026. [Railway Hobby](https://docs.railway.com/pricing/plans) has a USD 5 monthly minimum credited against usage. CPU, memory, storage and egress can exceed that amount, particularly across multiple always-on services. Use private networking and calculate total service usage before authorizing spend. [Render's free tier](https://render.com/docs/free) can spin web services down, deletes free PostgreSQL after 30 days, offers no free PostgreSQL backups, and provides a nonpersistent free key-value instance. Those limits are unsuitable for this multi-service always-on topology. A single approved Linux VM with persistent disks can run the provided Compose stack directly.

The public configuration was prepared for an approved host. This repository does not claim a public deployment or demo URL.

## Retention, recovery and integrations

- Set `DATA_RETENTION_ENABLED=true` and `DATA_RETENTION_DAYS` to expire unlinked telemetry by processing time in short batches. Linked alert evidence is preserved. This policy does not delete case records, audit logs, reports, historical ingestion counters or replay payloads. Use a separate approved policy for those records.
- Workspace administrators can schedule daily and weekly reports. The maintenance process creates the same tenant-scoped snapshots used for manual exports and stores them in the report library. A failed schedule remains due for retry.
- For licensed country lookups, provision a [GeoLite2 or GeoIP2 country database](https://www.maxmind.com/en/create-account), keep it outside Git and set `GEOIP_COUNTRY_FILE`. Include `compose.geoip.yml` with the base file. The read-only mount goes only to the API. Private, multicast and synthetic addresses remain excluded.
- For mail, set `SMTP_HOST`, `SMTP_FROM`, and optionally `SMTP_PORT`, `SMTP_USERNAME` and `SMTP_PASSWORD` with a TLS-enabled mail relay. Users can opt in to severity-based notifications. Set `PASSWORD_RESET_ORIGIN` to one of the configured HTTPS origins to enable expiring, single-use reset links and session revocation.
- For webhook delivery, set an operator-controlled `NOTIFICATION_WEBHOOK_URL`, `NOTIFICATION_WEBHOOK_ORG` and a random `NOTIFICATION_WEBHOOK_SECRET` of at least 32 characters. Delivery is limited to high and critical notifications from that tenant. Verify `X-ThreatLens-Signature` against the raw body and deduplicate using `Idempotency-Key`. Attempts are bounded. Payloads omit raw evidence.
- External AI commentary requires an approved provider credential and `AI_ALLOW_DATA_EGRESS=true`. The local evidence summary remains available without any provider.

Create protected backups and rehearse restoration to a new database:

```sh
python scripts/database_backup.py backup backups/threatlens.dump
python scripts/database_backup.py restore backups/threatlens.dump restore_rehearsal
```

The script uses PostgreSQL's custom archive format and refuses an existing restore target. Store encrypted, access-controlled off-host copies and verify event counts, migration version, roles, and dashboard metrics before any production cutover. The Redis queue is reconstructible from the PostgreSQL transactional outbox for unprocessed jobs. Pause writers during a planned cutover and validate worker recovery before reopening ingestion. Keep research and synthetic model artifacts separately from the database archive.

For GeoIP, mount a licensed MaxMind-compatible country database read-only and set `GEOIP_DATABASE_PATH` in the API service environment. The map uses Natural Earth geometry via World Atlas.
