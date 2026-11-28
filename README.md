<img src="docs/images/threatlens-logo.png" width="64" height="64" alt="ThreatLens AI logo">

# ThreatLens AI

[![ThreatLens checks](https://github.com/saifmodan2006/threatlens-ai/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/saifmodan2006/threatlens-ai/actions/workflows/ci.yml?query=branch%3Amain)

**See threats. Understand risks. Stay ahead.**

ThreatLens AI is a security operations workspace for authorized telemetry. It ingests events, measures data quality, detects suspicious patterns and preserves the evidence behind analyst decisions. The local demo uses fictional assets and synthetic event records.

## Run locally

Use Docker with Compose and Python 3.10 or newer on Windows, Linux or macOS. Run these commands from the repository root.

```sh
python scripts/setup.py
docker compose up --build -d --wait
```

Use `python3` on systems where that is the Python command. Windows users can also run `pwsh -NoProfile -File scripts/setup.ps1`.

Open [ThreatLens AI](http://127.0.0.1:8080) to explore the platform. Select **Sign in**, then **Launch demo workspace** to create an isolated session that loads 720 synthetic events through the normal queue. To use your own records, select **Create account** and open **Data Sources**. For a reproducible upload, use [the sample records](data/sample/authorized-event.json), select Synthetic, and view **All activity** because the sample has historical timestamps.

The setup script generates an ignored `.env` file. For a reusable demo login, set `DEMO_ADMIN_EMAIL` and a password of at least 12 characters in `.env` before startup. The one-click workspace needs no preset account or provider key. The identity role determines available actions.

```powershell
docker compose run --rm --no-deps api python -m apps.api.ml
docker compose restart api worker
```

Training is optional. New compatible events receive predictions after the trained artifact is loaded. Replay synthetic data from **Data Sources** to see predictions in **ML Laboratory**. For external model commentary, set the provider, model and key and enable `AI_ALLOW_DATA_EGRESS`. The default evidence summaries run locally.

## Workspace preview

![ThreatLens AI security overview from the running demo](docs/screenshots/overview.png)

See [sign-in](docs/screenshots/sign-in.png), [advanced event filters](docs/screenshots/advanced-filters.png), and [incident investigation](docs/screenshots/investigation.png) from the running synthetic demo.

## Measured performance

| Synthetic workload | Latest measured result |
|---|---:|
| All-time dashboard p95 at 1 million events | 0.107 s |
| Dashboard p95 with 32 readers during 100 events/s ingestion | 0.916 s |
| Ingestion p95 during the same mixed load | 1.630 s |
| Mixed-load records committed in 60 seconds | 6,000 |

All 2,176 dashboard requests succeeded in the mixed run. See [the benchmark comparison](docs/PERFORMANCE.md#portfolio-upgrade-verification) for earlier runs and reproduction details.

## Workflows

- **Monitor and explore.** Filter live and historical events, inspect normalized records, save searches, and export scoped results.
- **Investigate.** Review alert evidence, update case status, assign analysts, record notes, and summarize linked events.
- **Analyze.** Inspect network volume, alert severity, statistical distributions, correlation, quality and ML results.
- **Share.** Generate PDF, Excel, CSV and JSON report snapshots. Connect Power BI to tenant-scoped reporting views.
- **Administer.** Register assets, configure versioned rules and expiring indicators, manage members and inspect audit activity.

## Research model comparison

Results measure the named 175,341-row UNSW-NB15 holdout. Thresholds were selected on a separate validation set. The synthetic live-demo model has separate results.

| Classifier | Precision | Recall | F1 | False-positive rate |
|---|---:|---:|---:|---:|
| Majority | 68.06% | 100.00% | 0.8100 | 100.00% |
| Logistic regression | 96.28% | 87.92% | 0.9191 | 7.25% |
| Random forest | 98.22% | 88.22% | 0.9295 | 3.40% |
| XGBoost, basic flows | 97.07% | 86.50% | 0.9148 | 5.57% |
| **XGBoost, expanded flows** | **97.67%** | **89.64%** | **0.9348** | **4.56%** |

The selected model reached **0.8924 F1** on the 108,928 holdout rows with unseen expanded feature vectors. The case study documents the dataset, TreeSHAP, drift diagnostics, label prevalence and remaining limitations. [Case study](docs/CASE_STUDY.md) · [Reproduce the research](docs/DATA_ANALYTICS.md)

## Architecture and repository

```mermaid
flowchart LR
    Browser["Analyst browser"] --> Gateway["Caddy HTTPS gateway"]
    Producer["Authorized telemetry"] --> Gateway
    Gateway --> Web["Next.js workspace"]
    Gateway --> API["FastAPI REST and WebSocket"]
    API --> PG[("PostgreSQL<br/>events, outbox, evidence, rollups")]
    API --> Queue[("Redis Streams")]
    Queue --> Worker["Detection and inference worker"]
    Worker --> PG
    Worker --> Queue
    Replay["Synthetic or historical replay"] --> PG
    Maintenance["Scheduled reports, retention, notifications"] --> PG
    PG --> BI["Tenant-scoped SQL views and Power BI"]
    Research["Authorized research CSVs"] --> Notebooks["Offline evaluation and notebooks"]
```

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

With the stack running, run `npm ci`, `npm run typecheck`, `npm run lint`, `npm test`, `npx playwright install chromium` and `npx playwright test` from `apps/web`. The browser suite creates isolated demo workspaces. Use `CHROME_PATH` for an existing Chromium browser executable and `SCREENSHOTS` for an output directory. Run `ruff check apps scripts tests` from the root.

See the [engineering report](docs/ENGINEERING_REPORT.md), [performance measurements](docs/PERFORMANCE.md) and [build status](BUILD_STATUS.md) for verification, open requirements and stack deviations. See [contributing](CONTRIBUTING.md) and the [MIT license](LICENSE) for the original code. Third-party research datasets retain their publisher terms.
