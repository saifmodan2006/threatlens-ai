"""Concurrent authenticated dashboard reads and paced ingestion in one synthetic workspace."""
import argparse
import asyncio
import json
import time
from collections import Counter
from contextlib import AsyncExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from itertools import islice

import httpx
import numpy as np
from sqlalchemy import func, select
from starlette.responses import Response

from apps.api import db, security
from apps.api.telemetry import synthetic


def mint(conn, user, org):
    response = Response()
    security.session(conn, response, user, org)
    return response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]


@contextmanager
def credentials(org, readers):
    o, m, u = db.organizations.c, db.members.c, db.users.c
    workspace = select(u.id).join(db.members, m.user == u.id).join(db.organizations, o.id == m.org).where(
        o.id == org, o.name == "Ingestion benchmark", m.role == "admin", u.email.like("benchmark-%@example.test")
    ).limit(1)
    ids, tokens = [], []
    with db.engine.begin() as conn:
        analyst = conn.scalar(workspace)
        if not analyst:
            raise RuntimeError("Select an isolated synthetic ingestion benchmark workspace")
        producer_token = mint(conn, analyst, org)
        for _ in range(readers):
            reader = db.insert(conn, db.users, email=f"dashboard-load-{db.uid()}@example.test",
                               password=security.dummy_hash)
            ids.append(reader)
            db.insert(conn, db.members, org=org, user=reader, role="viewer")
            tokens.append(mint(conn, reader, org))
    try:
        yield producer_token, tokens
    finally:
        with db.engine.begin() as conn:
            hashes = [security.token_hash(token) for token in [producer_token, *tokens]]
            conn.execute(db.sessions.delete().where(db.sessions.c.id.in_(hashes), db.sessions.c.org == org))
            conn.execute(db.members.delete().where(db.members.c.org == org, db.members.c.user.in_(ids)))
            conn.execute(db.users.delete().where(db.users.c.id.in_(ids)))


def dataset_size(org):
    with db.engine.connect() as conn:
        return conn.scalar(select(func.count()).where(db.events.c.org == org))


def finished_jobs(org, ids):
    j = db.jobs.c
    with db.engine.connect() as conn:
        return conn.execute(select(j.id, j.accepted, j.rejected, j.duplicates, j.errors)
                            .where(j.org == org, j.id.in_(ids),
                                   j.accepted + j.rejected + j.duplicates + j.errors > 0)).all()


def percentiles(samples):
    return {f"p{p}_seconds": round(float(np.percentile(samples, p)), 4) if samples else None for p in (50, 95, 99)}


async def run(args, producer, readers):
    async with AsyncExitStack() as stack:
        clients = [
            await stack.enter_async_context(httpx.AsyncClient(
                base_url=args.url, cookies={security.COOKIE: token}, timeout=args.timeout))
            for token in readers
        ]
        return await measure(args, producer, clients)


async def measure(args, producer, readers):
    clock = time.perf_counter
    expected = args.duration * args.rate
    events = synthetic(expected)
    event_clock = datetime.now(timezone.utc) - timedelta(seconds=1)
    run_id = db.uid()[:8]
    source = f"Dashboard mixed load {run_id}"
    start = clock() + .2
    end = start + args.duration
    dashboard, pending, committed, ingestion_errors = [], {}, [], []
    producer_done = False
    active_reads, peak_reads, full_concurrency_starts = 0, 0, 0

    async def wait_until(deadline):
        await asyncio.sleep(max(0, deadline - clock()))

    async def read_once(client, high_water):
        nonlocal active_reads, peak_reads, full_concurrency_starts
        began = clock()
        active_reads += 1
        peak_reads = max(peak_reads, active_reads)
        full_concurrency_starts += active_reads == len(readers)
        count, failure = None, None
        try:
            response = await client.get("/api/v1/analytics/overview", params={"hours": 0})
            if response.status_code != 200:
                failure = "HTTP " + str(response.status_code)
            else:
                body = response.json()
                count = body["metrics"]["events"]
                if not high_water <= count <= args.start_events + expected:
                    failure = f"Unexpected event count {count}"
                elif not {"timeline", "recent_alerts", "severity", "resolution"} <= body.keys():
                    failure = "Incomplete dashboard response"
                elif len(body["timeline"]) < 500 and sum(point["events"] for point in body["timeline"]) != count:
                    failure = "Timeline and event total disagree"
                else:
                    high_water = count
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            failure = type(error).__name__
        finally:
            active_reads -= 1
        dashboard.append((began, clock(), count, failure))
        return high_water

    async def read(client):
        high_water = args.start_events
        await wait_until(start)
        while clock() < end:
            began = clock()
            high_water = await read_once(client, high_water)
            await wait_until(min(end, began + args.reader_interval))

    async def read_waves():
        high_water = [args.start_events] * len(readers)
        await wait_until(start)
        while clock() < end:
            began = clock()
            high_water = await asyncio.gather(*(read_once(client, seen) for client, seen in zip(readers, high_water)))
            await wait_until(min(end, began + args.reader_interval))

    async def produce():
        nonlocal producer_done
        async with httpx.AsyncClient(base_url=args.url, cookies={security.COOKIE: producer}, timeout=args.timeout) as client:
            try:
                for tick in range(args.duration):
                    await wait_until(start + tick)
                    rows = list(islice(events, args.rate))
                    for index, row in enumerate(rows):
                        row["timestamp"] = (event_clock + timedelta(seconds=tick + index / args.rate)).isoformat()
                        row["asset"] = f"Mixed-{run_id}-{row['asset']}"
                    submitted = clock()
                    try:
                        response = await client.post("/api/v1/events/batch",
                                                     json={"source": source, "mode": "synthetic", "records": rows})
                        response.raise_for_status()
                        payload = response.json()
                        if payload.get("queued") != args.rate or payload.get("rejected") != 0:
                            ingestion_errors.append("A batch was rejected or skipped the worker")
                        else:
                            pending[payload["id"]] = submitted
                    except (httpx.HTTPError, KeyError, ValueError) as error:
                        ingestion_errors.append(type(error).__name__ + " " + str(error))
            finally:
                producer_done = True

    async def observe():
        while pending or not producer_done:
            if pending:
                rows = await asyncio.to_thread(finished_jobs, args.org, list(pending))
                now = clock()
                for key, accepted, rejected, duplicates, errors in rows:
                    submitted = pending.pop(key)
                    if accepted != args.rate or rejected or duplicates or errors:
                        ingestion_errors.append(f"Batch committed {accepted} rows with rejects, duplicates or errors")
                    committed.append((now, now - submitted, accepted))
                if pending and now - min(pending.values()) > args.timeout:
                    ingestion_errors.append("A batch exceeded the durable commit deadline")
                    pending.clear()
            await asyncio.sleep(.05)

    read_tasks = [read_waves()] if args.sync_waves else [read(client) for client in readers]
    await asyncio.gather(produce(), observe(), *read_tasks)
    successful = [item for item in dashboard if item[3] is None]
    reads_in_window = [item for item in successful if item[1] <= end]
    seen = [item[2] for item in successful]
    row_latencies = np.repeat([latency for _, latency, _ in committed], [size for _, _, size in committed])
    final_count = await asyncio.to_thread(dataset_size, args.org)
    accepted = sum(item[2] for item in committed)
    if final_count != args.start_events + expected or accepted != expected:
        ingestion_errors.append(f"Stored {final_count} total events and observed {accepted} new records")
    committed_in_window = sum(size for stamp, _, size in committed if stamp <= end)
    completion = max((stamp for stamp, _, _ in committed), default=start)
    ten_second_windows = [0] * (args.duration // 10)
    for completed, _, size in committed:
        offset = int((completed - start) // 10)
        if 0 <= offset < len(ten_second_windows):
            ten_second_windows[offset] += size
    reads = {
        "clients": len(readers), "reader_min_interval_seconds": args.reader_interval,
        "peak_in_flight": peak_reads, "mean_in_flight": round(sum(max(0, min(finish, end) - began)
                                                                for began, finish, _, _ in dashboard) / args.duration, 3),
        "full_concurrency_starts": full_concurrency_starts,
        "synchronized_waves": args.sync_waves,
        "waves_started": len(dashboard) // len(readers) if args.sync_waves else None,
        "requests": len(dashboard), "successful": len(successful),
        "completed_per_second_during_load": round(len(reads_in_window) / args.duration, 2),
        "errors": dict(Counter(item[3] for item in dashboard if item[3])),
        "events_seen_min": min(seen, default=None), "events_seen_max": max(seen, default=None),
        **percentiles([finish - began for began, finish, _, _ in successful]),
        "max_seconds": round(max((finish - began for began, finish, _, _ in successful), default=0), 4),
        "all_attempts_p95_seconds": percentiles([finish - began for began, finish, _, _ in dashboard])["p95_seconds"],
    }
    return {
        "duration_seconds": args.duration, "initial_events": args.start_events, "final_events": final_count,
        "dashboard": reads,
        "ingestion": {
            "target_events_per_second": args.rate, "offered_events": expected, "committed_events": accepted,
            "committed_during_load": committed_in_window,
            "durable_events_per_second_with_drain": round(accepted / max(args.duration, completion - start), 2),
            "full_ten_second_windows_commits": ten_second_windows, "errors": ingestion_errors,
            **percentiles(row_latencies.tolist()),
        },
        "finished_utc": datetime.now(timezone.utc).isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://api:8000")
    parser.add_argument("--org", required=True)
    parser.add_argument("--start-events", type=int, default=1_000_000)
    parser.add_argument("--readers", type=int, default=8)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--rate", type=int, default=100)
    parser.add_argument("--reader-interval", type=float, default=.25)
    parser.add_argument("--timeout", type=float, default=35)
    parser.add_argument("--sync-waves", action="store_true", help="Launch one request per reader together in each wave")
    args = parser.parse_args()
    if not (1 <= args.readers <= 32 and args.duration >= 10 and 1 <= args.rate <= 1000
            and args.reader_interval >= .2 and args.timeout > 0):
        parser.error("Invalid load parameters")
    with credentials(args.org, args.readers) as (producer, readers):
        records = dataset_size(args.org)
        if records != args.start_events:
            raise RuntimeError(f"Expected {args.start_events} starting events, found {records}")
        result = asyncio.run(run(args, producer, readers))
    print(json.dumps(result, indent=2))
    dashboard = result["dashboard"]
    ingestion = result["ingestion"]
    if (dashboard["errors"] or dashboard["p95_seconds"] is None or dashboard["p95_seconds"] >= 2
            or dashboard["peak_in_flight"] != args.readers
            or (args.sync_waves and dashboard["full_concurrency_starts"] != dashboard["waves_started"])
            or ingestion["errors"] or ingestion["committed_during_load"] != ingestion["offered_events"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
