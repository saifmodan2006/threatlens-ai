"""Measure API submission through durable PostgreSQL visibility for synthetic events."""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from itertools import islice

import httpx
import numpy as np
from sqlalchemy import func, select

from apps.api import db
from apps.api.telemetry import synthetic


def counts(connection, org):
    result = {}
    for name, table in (("events", db.events), ("alerts", db.alerts), ("incidents", db.incidents), ("predictions", db.predictions)):
        result[name] = connection.scalar(select(func.count()).where(table.c.org == org))
    return result


def run(args, client, connection, org):
    events = synthetic(args.rows, end=datetime.now(timezone.utc))
    jobs = db.jobs.c
    outstanding = {}
    completion = []
    next_observation = 0.0
    rows_observed = 0
    submitted = 0
    max_outstanding = 0
    admission_retries = 0
    clock = time.monotonic
    started = clock()
    report_at = started + 15

    def observe():
        nonlocal next_observation, rows_observed, report_at
        records = []
        if outstanding:
            records = connection.execute(select(jobs.id, jobs.accepted, jobs.duplicates, jobs.rejected, jobs.errors)
                                         .where(jobs.org == org, jobs.id.in_(list(outstanding)))).all()
        observed_at = clock()
        next_observation = observed_at + args.poll
        for key, accepted, duplicates, rejected, errors in records:
            if not (accepted or duplicates or rejected or errors):
                continue
            sent_at, expected = outstanding.pop(key)
            if accepted != expected or duplicates or rejected or errors:
                raise RuntimeError(f"Unexpected job outcome for {key}: {accepted=}, {duplicates=}, {rejected=}, {errors=}")
            completion.append((observed_at - started, observed_at - sent_at, accepted))
            rows_observed += accepted
        if observed_at >= report_at:
            print(f"submitted={submitted} committed={rows_observed} elapsed={observed_at-started:.1f}s",
                  file=sys.stderr, flush=True)
            report_at = observed_at + 15
        if outstanding and observed_at - min(sent for sent, _ in outstanding.values()) > args.job_timeout:
            raise TimeoutError("A submitted batch did not become visible in PostgreSQL before the deadline")

    def wait_until(ready):
        while not ready():
            if clock() >= next_observation:
                observe()
            if not ready():
                time.sleep(min(args.poll, .05))

    for batch in iter(lambda: list(islice(events, args.batch)), []):
        planned_at = started + submitted / args.rate if args.rate else started
        wait_until(lambda: len(outstanding) < args.inflight and clock() >= planned_at)
        sent_at = clock()
        while True:
            reply = client.post("/api/v1/events/batch", json={"source": "Benchmark telemetry", "mode": "synthetic", "records": batch})
            if reply.status_code != 429:
                break
            admission_retries += 1
            if clock() - sent_at > args.job_timeout:
                raise TimeoutError("Rate limiting or backpressure prevented progress")
            retry_at = clock() + .25
            wait_until(lambda: clock() >= retry_at)
        reply.raise_for_status()
        job = reply.json()
        if job.get("queued") != len(batch) or job.get("rejected") != 0:
            raise RuntimeError(f"Batch did not enter the Redis path: {job}")
        outstanding[job["id"]] = sent_at, len(batch)
        max_outstanding = max(max_outstanding, len(outstanding))
        submitted += len(batch)
        if clock() >= next_observation:
            observe()

    wait_until(lambda: not outstanding)
    elapsed = completion[-1][0]
    durable_counts = counts(connection, org)
    if rows_observed != args.rows or durable_counts["events"] != args.rows:
        raise RuntimeError(f"Run stored unexpected event totals: {rows_observed=} {durable_counts=}")
    sample = np.repeat([latency for _, latency, _ in completion], [size for _, _, size in completion])
    windows = [0] * int(elapsed // 10)
    for seen, _, size in completion:
        index = int(seen // 10)
        if index < len(windows):
            windows[index] += size
    return {
        "rows": args.rows, "target_rate": args.rate or None, "batch_size": args.batch,
        "max_inflight": args.inflight, "observed_inflight_peak": max_outstanding,
        "jobs": len(completion), "admission_retries": admission_retries,
        "elapsed_seconds": round(elapsed, 3), "durable_events_per_second": round(args.rows / elapsed, 2),
        "p50_seconds": round(float(np.percentile(sample, 50)), 3),
        "p95_seconds": round(float(np.percentile(sample, 95)), 3),
        "p99_seconds": round(float(np.percentile(sample, 99)), 3),
        "max_seconds": round(float(sample.max()), 3),
        "full_10_second_windows": len(windows),
        "lowest_full_10_second_window_eps": min(windows) / 10 if windows else None,
        "highest_full_10_second_window_eps": max(windows) / 10 if windows else None,
        "database_counts": durable_counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--rows", type=int, default=3000)
    parser.add_argument("--rate", type=float, default=0, help="Target arrival rate in records/second; zero sends without pacing")
    parser.add_argument("--batch", type=int, default=100)
    parser.add_argument("--inflight", type=int, default=3)
    parser.add_argument("--poll", type=float, default=.05)
    parser.add_argument("--job-timeout", type=float, default=90)
    parser.add_argument("--overview", action="store_true")
    args = parser.parse_args()
    if not (args.rows > 0 and 1 <= args.batch <= 1000 and 1 <= args.inflight <= 100
            and args.rate >= 0 and args.poll > 0 and args.job_timeout > 0):
        parser.error("Expected positive sizes and timings, a batch of at most 1,000 and at most 100 in-flight jobs")
    with httpx.Client(base_url=args.url, timeout=30) as client, db.engine.connect() as connection:
        if connection.dialect.name != "postgresql":
            raise RuntimeError("Set DATABASE_URL to the PostgreSQL database used by the API")
        suffix = str(time.time_ns())
        response = client.post("/api/v1/auth/register", json={"email": f"benchmark-{suffix}@example.test",
                               "password": db.uid(), "organization": "Ingestion benchmark"})
        response.raise_for_status()
        org = response.json()["org"]
        print(f"workspace={org} target_rows={args.rows}", file=sys.stderr, flush=True)
        result = run(args, client, connection, org)
        result["finished_utc"] = datetime.now(timezone.utc).isoformat()
        if args.overview:
            start = time.monotonic()
            try:
                overview = client.get("/api/v1/analytics/overview", params={"hours": 0}, timeout=60)
                overview.raise_for_status()
                result["overview_events"] = overview.json()["metrics"]["events"]
                result["overview_seconds"] = round(time.monotonic() - start, 3)
            except httpx.HTTPError as error:
                result["overview_error"] = str(error)
        print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
