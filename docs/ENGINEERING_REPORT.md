# ThreatLens AI engineering report

## Delivery

ThreatLens AI runs locally as a defensive security operations workspace at [127.0.0.1:8080](http://127.0.0.1:8080). The app processes authorized batch uploads, Suricata-style normalized telemetry and historical or synthetic replay through PostgreSQL and Redis Streams. Analysts can inspect evidence, update findings and cases, evaluate rules, manage assets and indicators, and produce evidence summaries and reports.

The monorepo uses `apps/web` for the Next.js application, `apps/api` for FastAPI and shared processing services, `infrastructure` for the gateway and images, `data` and `notebooks` for fixtures and analysis, `sql` and `powerbi` for reporting, and `tests`, `scripts` and `docs` for validation and operations.

```powershell
pwsh -NoProfile -File scripts/setup.ps1
docker compose up --build -d --wait
```

Open the app and select **Launch demo workspace** to create an isolated session. Configure `DEMO_ADMIN_EMAIL` and `DEMO_ADMIN_PASSWORD` in the ignored `.env` if a reusable local account is desired. Environment and deployment requirements are covered in the [deployment guide](DEPLOYMENT.md). This stack applied Alembic revision `0006` and verified the backfilled event counts and alert visibility against the stored records.

## Data and analysis

The demo ingests 720 deterministic synthetic events against six fictional assets. In the captured 24-hour demo, 62 qualified as flagged events, 24 had critical alerts, and the correlation logic grouped findings into 26 active investigations. The demo used reserved addresses. The map excludes synthetic telemetry, so those locations do not appear as real geography.

All nine notebooks ran in the Linux container. The research pipeline and published corpus sources are documented in [data analytics](DATA_ANALYTICS.md). The publisher download forms or authentication restricted corpus acquisition. The delivered evaluation uses synthetic aggregate flow features.

## Model evaluation

The 60/20/20 chronological evaluation selected logistic regression over the majority baseline, random forest and XGBoost. In 707 held-out flows, average precision was 0.608, ROC-AUC was 0.890, precision was 0.394, recall was 0.845, F1 was 0.538 and the false-positive rate was 17.5%. The Isolation Forest average precision was 0.349. The lab exposes the confusion matrix, permutation importance, and per-event marginal feature explanations. [Measured results](model-results.json)

## Verification and operations

See [build status](../BUILD_STATUS.md) for acceptance status and [performance](PERFORMANCE.md) for reproducible measurements. Six API tests passed for sessions, roles, tenant isolation, validation, alert evidence, incident changes, streaming scenarios, exports, inference compatibility and AI opt-in. Three Playwright tests passed for the desktop investigation flow, mobile use and all 18 destinations. The outage check verified durable staging during a Redis outage and stored events after a PostgreSQL restart. Authentication, cookies, authorization, data minimization, parameterized queries, rate limits and spreadsheet formula neutralization are detailed in [security](SECURITY.md).

PostgreSQL reporting views were tested with a role limited to one workspace, a role without a mapping, and a denied read against the base event table. The [Power BI package](POWER_BI.md) includes view definitions, an exported synthetic sample, Power Query M, DAX, a date dimension and dashboard construction guidance. Power BI Desktop report creation was unavailable.

Screenshots of the running product are in [sign-in](screenshots/sign-in.png), [overview](screenshots/overview.png), and [incident investigation](screenshots/investigation.png).

## Ingestion optimization and validation

The worker now checks the PostgreSQL outbox every 50 ms when idle. Redis publication and acknowledgements are grouped. Submission and processing use separate workspace locks, so accepting new work does not wait behind rule evaluation. The worker batches PostgreSQL writes for events, findings, evidence and predictions. Count rules use one bounded, account- and replay-aware lookup per batch.

| Run | Committed events | End-to-end throughput | p95 latency |
|---|---:|---:|---:|
| Paced at 110 events/s | 6,600 | 111.10 events/s | 0.472 s |
| Million-record run, 500 rows per batch and two in flight | 1,000,000 | 1,377.03 events/s | 1.201 s |

Both measured runs surpassed 100 events/s with p95 under two seconds. The paced run committed 110 events/s in each complete ten-second window. The million-record run took 726.203 seconds and PostgreSQL confirmed 1,000,000 events, 117,986 alerts, 16 incidents and 584,833 predictions. The dashboard API returned the same event count in 5.455 seconds in the original ingestion run. Both runs used one worker with Redis persistence, default detection rules and the trained synthetic model enabled. Latency runs from HTTP submission to observed PostgreSQL commit. [Method and reproduction](PERFORMANCE.md) · [Paced results](benchmarks/ingestion-paced.json) · [Million-record results](benchmarks/ingestion-million.json)

The seven-test API and PostgreSQL suite passed, including a regression that compares batched count-rule evidence against the single-event lookup across account, source, replay and timestamp boundaries. A separate recovery test staged records while Redis was offline, reclaimed a pending message after restart, and verified exactly one event and one alert for a batch containing a duplicate and an invalid record. The optimized worker is active in the local stack.

## All-time dashboard benchmark

The all-time endpoint now reads transactionally maintained daily event and prediction counters. A migration backfills retained records. Covering indexes and a shared alert scope reduce repeated scans while keeping alerts and incidents tied to current evidence.

The rerun used the same 1,000,000-event workspace. Five baseline requests had p95 latency of 9.1047 seconds. After optimization and the smaller-workspace planner fix, all 20 requests returned in under two seconds, with a median of 1.0764 seconds, p95 of 1.5173 seconds and a maximum of 1.5778 seconds. The first request after restarting PostgreSQL took 1.5141 seconds. The full response matched the baseline apart from the refresh timestamp. [Measurement and reproduction](PERFORMANCE.md) · [Raw optimized results](benchmarks/dashboard-million-optimized.json)

The post-rollup paced ingestion test retained 111.26 committed events/s at p95 0.270 seconds. It exposed a bad plan for a newer 6,600-event workspace in the same database. The final scoped planner fix reduced that workspace's dashboard p95 to 0.0908 seconds. Eight API and PostgreSQL tests passed, including parity for tenant, source and severity filters and checks that counters stay correct through event and prediction changes. [Smaller-workspace retest](benchmarks/dashboard-6600-regression.json)

## Concurrent dashboard and ingestion benchmark

The final mixed-load run started at 1,000,000 events in one workspace. Eight authenticated dashboard clients read the all-time endpoint while the worker ingested 100 events per second into that same workspace for 60 seconds. PostgreSQL maintains alert visibility and group counts transactionally. The unfiltered endpoint reads those counters and current workflow state in one consistent snapshot.

| Measured result | Optimized |
|---|---:|
| Dashboard requests | 1,846, all successful |
| Peak requests in flight | 8 |
| Dashboard p50 / p95 / p99 | 0.0587 / 0.1141 / 0.2701 s |
| Dashboard maximum | 2.4871 s |
| Ingestion | 6,000 committed during load, 100.00 events/s |
| Durable ingestion p95 | 0.6168 s |

The dashboard passed the two-second p95 target and showed the live count reach 1,006,000. Every ten-second window committed 1,000 events. The baseline on equivalent starting data returned 19 successful dashboard responses out of 712 attempts and logged PostgreSQL shared-memory failures. Before the final run, the optimized response still matched the prior million-record digest apart from its refresh timestamp. Eight API and PostgreSQL tests passed, including changes to evidence links and alert metadata. [Mixed-load method](PERFORMANCE.md) · [Measured results](benchmarks/dashboard-mixed-optimized.json)

## 32-client dashboard load test

The follow-up restored a separate benchmark copy to exactly 1,000,000 records and verified its dashboard payload against the retained digest. For 60 seconds, 32 authenticated readers issued synchronized all-time dashboard requests while the same workspace ingested 100 events per second.

All **2,688 requests** succeeded across **84 waves**, each reaching 32 requests in flight. Dashboard p95 was **0.8429 seconds**, below the two-second target. Median latency was 0.5412 seconds, p99 was 1.2367 seconds, and the slowest request took 1.3892 seconds.

The worker committed **6,000 events during the test**, averaging **100 events/s**, with p95 submission-to-observed-commit latency of 1.2583 seconds. Ten-second commit counts ranged from 900 to 1,100. The dashboard and PostgreSQL both reached 1,006,000 events. [Workload and measurement details](PERFORMANCE.md) · [Raw 32-client results](benchmarks/dashboard-mixed-32.json)

## Portfolio upgrade and remaining work

The [portfolio rerun](PERFORMANCE.md#portfolio-upgrade-verification) measured an unchanged all-time dashboard payload at 1 million rows and dashboard p95 of 0.9161 seconds during 100 events/s ingestion. The [research study](CASE_STUDY.md) preserves the named UNSW-NB15 holdout, documents measured model comparisons, and includes TreeSHAP and a versioned distribution monitor.

The production preparation adds tenant-scoped scheduled reports, advanced filters, notification preferences, optional delivery and password reset, evidence-preserving retention, lint and unit-test gates, and a public synthetic-demo configuration. Real GeoIP data, externally delivered mail and webhooks, live external AI, Power BI Desktop and a publicly hosted workflow require the corresponding environment or credentials. The research model remains outside runtime ingestion. See [deployment and operations](DEPLOYMENT.md) and [build status](../BUILD_STATUS.md).
