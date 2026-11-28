<img src="docs/images/threatlens-logo.png" width="64" height="64" alt="ThreatLens AI logo">

# ThreatLens AI

**See threats. Understand risks. Stay ahead.**

ThreatLens AI is a security operations workspace for authorized telemetry. It ingests events, measures data quality, detects suspicious patterns and preserves the evidence behind analyst decisions. The local demo uses fictional assets and synthetic event records.

## Run locally

Requirements are Docker Desktop with Compose and PowerShell 7. From the repository root:

```powershell
pwsh -NoProfile -File scripts/setup.ps1
docker compose up --build -d --wait
```

Open [ThreatLens AI](http://127.0.0.1:8080) to explore the platform. Select **Sign in**, then **Launch demo workspace** to create an isolated session that loads 720 synthetic events through the normal queue. To use your own records, select **Create account** and open **Data Sources**. For a reproducible upload, use [the sample records](data/sample/authorized-event.json), select Synthetic, and view **All activity** because the sample has historical timestamps.

The setup script generates an ignored `.env` file. For a reusable demo login, set `DEMO_ADMIN_EMAIL` and a password of at least 12 characters in `.env` before startup. The one-click workspace needs no preset account or provider key. The identity role determines available actions.

```powershell
docker compose run --rm --no-deps api python -m apps.api.ml
docker compose restart api worker
```

Training is optional. New compatible events receive predictions after the trained artifact is loaded. Replay synthetic data from **Data Sources** to see predictions in **ML Laboratory**. For external model commentary, set the provider, model and key and enable `AI_ALLOW_DATA_EGRESS`. The default evidence summaries run locally.

## Workspace preview

![ThreatLens AI security overview from the running demo](docs/screenshots/overview.png)

See [sign-in](docs/screenshots/sign-in.png) and [incident investigation](docs/screenshots/investigation.png) for the rest of the verified workflow.

## Workflows

- **Monitor and explore.** Filter live and historical events, inspect normalized records, save searches, and export scoped results.
- **Investigate.** Review alert evidence, update case status, assign analysts, record notes, and summarize linked events.
- **Analyze.** Inspect network volume, alert severity, statistical distributions, correlation, quality and ML results.
- **Share.** Generate PDF, Excel, CSV and JSON report snapshots. Connect Power BI to tenant-scoped reporting views.
- **Administer.** Register assets, configure versioned rules and expiring indicators, manage members and inspect audit activity.

## Architecture and repository

```text
apps/web       Next.js App Router, TypeScript, React Query, Tailwind, ECharts
apps/api       FastAPI, Pydantic, SQLAlchemy, Alembic, processing, replay and ML
infrastructure Docker images and Caddy gateway
data           Synthetic example and input schema
notebooks      Nine reproducible analytics notebooks
sql / powerbi  PostgreSQL views, Power Query M and DAX
tests          API and reporting role tests
scripts        Setup, ingestion, dataset preparation, checks and benchmarks
docs           Methods, measured results, screenshots and operations guidance
```

PostgreSQL is the durable data store. A transactional outbox publishes to Redis Streams. The worker validates stored jobs and writes detection evidence before acknowledgment. The UI receives authenticated WebSocket change signals and fetches stored data over REST.

See [architecture](docs/ARCHITECTURE.md), [data dictionary](docs/DATA_DICTIONARY.md), [API](docs/API.md), [detection](docs/DETECTION_ENGINE.md), [analytics and datasets](docs/DATA_ANALYTICS.md), [ML results](docs/ML_MODELS.md), [Power BI](docs/POWER_BI.md), [security](docs/SECURITY.md), and [deployment](docs/DEPLOYMENT.md).

## Tests and reproducibility

```powershell
docker compose run --rm --no-deps -v "${PWD}:/src:ro" -e PYTHONPATH=/src -w /src api pytest -q -p no:cacheprovider tests/test_api.py tests/test_ingestion_postgres.py tests/test_dashboard_postgres.py
docker compose run --rm --no-deps -v "${PWD}:/src:ro" -e PYTHONPATH=/src -e MPLCONFIGDIR=/tmp/matplotlib -w /src api python scripts/notebook_check.py
```

With the stack running, run `npm ci`, `npm run typecheck`, `npx playwright install chromium` and `npx playwright test` from `apps/web`. The browser suite creates isolated demo workspaces. Use `CHROME_PATH` for an existing Chromium browser executable and `SCREENSHOTS` for an output directory.

See the [engineering report](docs/ENGINEERING_REPORT.md), [performance measurements](docs/PERFORMANCE.md) and [build status](BUILD_STATUS.md) for verification, open requirements and stack deviations. See [contributing](CONTRIBUTING.md) and the [MIT license](LICENSE) for the original code. Third-party research datasets retain their publisher terms.
