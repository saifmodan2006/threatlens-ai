# Performance

Measured on November 28, 2026, in an isolated Docker Desktop project on Windows. The host has an Intel Core i7-8665U with eight logical processors and a 7.66 GiB Docker memory limit. The benchmark used PostgreSQL 17, Redis 7.4 with AOF and synchronous flush, one API process and one worker. The benchmark kept the four default detection rules, incident correlation and the trained synthetic classifier and anomaly model enabled.

| Run | Records stored | Input | End-to-end throughput | p95 latency |
|---|---:|---|---:|---:|
| Paced sustained load | 6,600 | 110 events/s, batches of 100 | 111.10 events/s | 0.472 s |
| Million-record ingestion | 1,000,000 | Unpaced, batches of 500, up to two in flight | 1,377.03 events/s | 1.201 s |

All five complete ten-second windows committed 110 events/s. The elapsed duration was 59.404 seconds, with p50 of 0.200 seconds and p99 of 0.641 seconds. PostgreSQL held 553 alerts, 208 incidents and 3,903 predictions for that workspace. The run observed zero admission retries and no rejected, duplicate or failed events. [Measured paced result](benchmarks/ingestion-paced.json)

The million-record run finished in 726.203 seconds. It committed all 2,000 batches with zero admission retries, rejects, duplicates or failures. Across its 72 complete ten-second windows, throughput ranged from 450 to 1,800 events/s. Latency was 0.633 seconds at p50 and 1.950 seconds at p99. The slowest batch took 3.794 seconds.

PostgreSQL held exactly 1,000,000 events, 117,986 alerts, 16 incidents and 584,833 predictions for the million-record workspace. A separate all-time dashboard API request returned 1,000,000 events in 5.455 seconds. [Measured million-record result](benchmarks/ingestion-million.json)

Fourteen Docker memory samples during the million-record run reached 151 MiB for the worker, 148 MiB for the API and driver, 12 MiB for Redis, and 2,226 MiB for PostgreSQL. These are sampled container values. After the run, the PostgreSQL benchmark database occupied 2.37 GiB, including the smaller warm-up and paced workspaces.

## All-time dashboard at 1 million records

The dashboard benchmark reused the retained million-record workspace and sent sequential, authenticated requests to `GET /api/v1/analytics/overview?hours=0` over Docker's internal HTTP network. Timing covers request start through receipt of the full response. The optimized run began after a PostgreSQL restart with the operating system cache left intact.

| Implementation | Requests | Median | p95 | Maximum |
|---|---:|---:|---:|---:|
| Baseline | 5 | 6.6731 s | 9.1047 s | 9.4414 s |
| Optimized | 20 | 1.0764 s | 1.5173 s | 1.5778 s |

All 20 optimized requests returned the full 1,000,000-event count in under two seconds. The first request after PostgreSQL restarted took 1.5141 seconds. The SHA-256 digest of the entire response, excluding its refresh timestamp, matched the baseline on every request. This is a sequential-request measurement for the retained dataset. [Baseline samples](benchmarks/dashboard-million-baseline.json) · [Optimized samples](benchmarks/dashboard-million-optimized.json)

PostgreSQL backfills daily event, threat, traffic, authentication and anomaly counters by workspace, source and severity. Statement triggers update them transactionally when events or predictions change. The endpoint calculates alert and incident figures from the current evidence links, reuses the workspace's visible-alert set, and uses covering indexes for relationship and recent-processing lookups. A planner setting scoped to the findings query prevents pathological nested loops when tenant sizes are heavily skewed.

The follow-up paced run still committed 111.26 events/s at p95 0.270 seconds. Its first dashboard request exposed the smaller-tenant planning regression. After the planner fix, six requests against that 6,600-event workspace returned p95 0.0908 seconds and a maximum of 0.0943 seconds. [Paced ingestion follow-up](benchmarks/ingestion-paced-dashboard-regression.json) · [Smaller-workspace dashboard retest](benchmarks/dashboard-6600-regression.json)

Run the dashboard benchmark against the retained synthetic workspace ID printed by the ingestion benchmark.

```powershell
Get-Content scripts/benchmark_dashboard.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --org WORKSPACE_ID --requests 20
```

## Concurrent dashboard reads during ingestion

Both runs started with exactly 1,000,000 events in equivalent copies of the same PostgreSQL benchmark workspace. Eight authenticated viewers read the unfiltered all-time endpoint for 60 seconds while an authorized producer submitted one 100-event batch per second to that workspace. Each reader held at most one request in flight and waited at least 250 ms between request starts. The producer used the normal Redis Streams worker with detection and the trained model enabled.

| Result | Baseline | Optimized |
|---|---:|---:|
| Dashboard requests completed successfully | 19 of 712 | 1,846 of 1,846 |
| Peak concurrent dashboard requests | 8 | 8 |
| Successful dashboard responses during load | 0.28/s | 30.75/s |
| Dashboard p95, successful requests | Unavailable | 0.1141 s |
| Events committed during the load window | 6,000 | 6,000 |

The baseline logged PostgreSQL shared-memory errors. Its attempted-response timings mix successful reads with early failures. The optimized run reached eight simultaneous requests on 27 launches and averaged 2.349 requests in flight. Dashboard p50 was 0.0587 seconds, p99 was 0.2701 seconds and the slowest response took 2.4871 seconds. The event count shown in successful dashboards advanced from 1,000,000 to 1,006,000, and the final PostgreSQL count matched.

The optimized worker committed 1,000 events in each of the six complete ten-second windows. Submission-to-observed-commit latency was 0.6168 seconds at p95. PostgreSQL maintains group counters and alert visibility in the same transactions as their source records. Unfiltered reads use those counters and indexed workflow lookups from one consistent snapshot. [Baseline mixed-load output](benchmarks/dashboard-mixed-baseline.json) · [Optimized mixed-load output](benchmarks/dashboard-mixed-optimized.json)

Run against an isolated synthetic workspace starting at 1,000,000 records. The run appends 6,000 events to that workspace.

```powershell
Get-Content scripts/benchmark_dashboard_mixed.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --org WORKSPACE_ID
```

## 32 synchronized dashboard clients during ingestion

A separate 60-second run started from an isolated copy restored to exactly 1,000,000 events. Before the load, its dashboard response matched the retained million-record digest. Thirty-two authenticated viewers launched one request each in synchronized waves against the unfiltered all-time endpoint. Each wave reached 32 requests in flight. The next wave started after the previous one completed and at least 250 ms after its start. One producer submitted 100 events per second to the same workspace through the normal ingestion path.

| Metric | Measured |
|---|---:|
| Waves reaching 32 requests in flight | 84 of 84 |
| Mean requests in flight during load | 24.311 |
| Successful dashboard requests | 2,688 of 2,688 |
| Dashboard throughput within the load window | 44.27 responses/s |
| Dashboard p50 / p95 / p99 | 0.5412 / 0.8429 / 1.2367 s |
| Dashboard maximum | 1.3892 s |
| Committed events during load | 6,000, averaging 100.00 events/s |
| Submission-to-observed-commit p95 | 1.2583 s |

The six ten-second windows committed 900, 1,000, 1,100, 1,000, 1,000 and 1,000 events. Dashboard responses showed the total advance from 1,000,000 to 1,006,000, matching PostgreSQL. The test exercised the deployed dashboard query path with the existing detection and model inference pipeline enabled. [Raw 32-client results](benchmarks/dashboard-mixed-32.json)

Run against an isolated benchmark workspace with exactly 1,000,000 starting events.

```powershell
Get-Content scripts/benchmark_dashboard_mixed.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --org WORKSPACE_ID --readers 32 --sync-waves --duration 60 --rate 100
```

## Portfolio upgrade verification

The retained synthetic benchmark database was copied and the previous mixed-load batch removed from the copy. The restored workspace had exactly 1,000,000 events. The 20-request all-time dashboard response digest matched the prior optimized payload, excluding its refresh timestamp. The 60-second mixed test used 32 synchronized readers and the existing inference and detection path.

| Metric | Prior optimized run | Portfolio rerun |
|---|---:|---:|
| All-time single-client p95, 20 requests | 1.5173 s | 0.1066 s |
| Mixed-load dashboard p95 | 0.8429 s | 0.9161 s |
| Mixed-load dashboard max | 1.3892 s | 1.2975 s |
| Successful mixed-load requests | 2,688 / 2,688 | 2,176 / 2,176 |
| Events committed during mixed load | 6,000 | 6,000 |
| Mixed-load ingestion p95 | 1.2583 s | 1.6304 s |

The first upgrade pass returned dashboard p95 of 1.6773 seconds and ingestion p95 of 2.7291 seconds. A tenant-scoped covering index for recent processing latency replaced the initial index and the benchmark was rerun without concurrent build activity. The final rerun met both two-second p95 targets. Mixed-load throughput and p95 did not match the earlier run exactly. Cache state and host contention limit direct latency attribution. [First pass](benchmarks/portfolio-dashboard-mixed32-first-pass.json) · [Single-client output](benchmarks/portfolio-dashboard-million.json) · [Final mixed output](benchmarks/portfolio-dashboard-mixed32.json)

## Ingestion measurement

- The driver submits deterministic synthetic events over HTTP to FastAPI. Input records pass through validation, the PostgreSQL outbox, Redis Streams and the regular worker.
- Latency begins before the HTTP submission. It ends when the corresponding successful job is visible to the benchmark on a separate PostgreSQL connection. This includes validation, admission, queue wait, processing, commit and observation delay.
- Percentiles weight each job by the number of events it committed. The observer checks at roughly 50 ms intervals when waiting, and also checks between submissions under load.
- Throughput includes the final queue drain. The paced driver sends its first batch immediately, so the five full ten-second windows give the clearest sustained-rate measurement.
- The previous 3,000-event run logged 206.7 events/s and 7.427 seconds p95 from receipt to the pre-commit processing stamp. Its batch size, backlog and latency boundary differ from the current measurement.

## Reproduction

Use a separate Compose project and the same model recipe. The benchmark creates a new workspace for each test. The driver observes commits through the PostgreSQL connection configured for the API container.

```powershell
docker compose -p threatlens-benchmark up -d --build --wait api worker
docker compose -p threatlens-benchmark run --rm --no-deps api python -m apps.api.ml
docker compose -p threatlens-benchmark restart worker
Get-Content scripts/benchmark.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --url http://api:8000 --rows 10000 --batch 500 --inflight 2
Get-Content scripts/benchmark.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --url http://api:8000 --rows 6600 --rate 110 --batch 100 --inflight 2
Get-Content scripts/benchmark.py -Raw | docker compose -p threatlens-benchmark exec -T api python - --url http://api:8000 --rows 1000000 --batch 500 --inflight 2 --overview
```

The synthetic mix and host constrain these results. Other traffic distributions, including a higher proportion of window-based rules, will have different costs.
