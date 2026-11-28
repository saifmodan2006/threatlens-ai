"""Time authenticated all-time reads against a retained synthetic benchmark workspace."""
import argparse
import hashlib
import json
import statistics
import time
from datetime import datetime, timezone

import httpx
import numpy as np
from sqlalchemy import select
from starlette.responses import Response

from apps.api import db, security


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://api:8000")
    parser.add_argument("--org", required=True, help="Retained ingestion benchmark workspace ID")
    parser.add_argument("--requests", type=int, default=12)
    parser.add_argument("--events", type=int, default=1_000_000)
    args = parser.parse_args()
    if args.requests < 1 or args.events < 1:
        parser.error("Request and expected event counts must be positive")

    o, m, u = db.organizations.c, db.members.c, db.users.c
    fixture = select(u.id).join(db.members, m.user == u.id).join(db.organizations, o.id == m.org).where(
        o.id == args.org, o.name == "Ingestion benchmark", u.email.like("benchmark-%@example.test")
    ).limit(1)
    with db.engine.begin() as conn:
        user = conn.execute(fixture).scalar_one_or_none()
        if not user:
            raise RuntimeError("Select a synthetic ingestion benchmark workspace")
        response = Response()
        security.session(conn, response, user, args.org)
        token = response.headers["set-cookie"].split(";", 1)[0].split("=", 1)[1]

    samples, checksum = [], None
    try:
        with httpx.Client(base_url=args.url, timeout=60, cookies={security.COOKIE: token}) as client:
            for _ in range(args.requests):
                start = time.perf_counter()
                response = client.get("/api/v1/analytics/overview", params={"hours": 0})
                duration = time.perf_counter() - start
                response.raise_for_status()
                body = response.json()
                if body["metrics"]["events"] != args.events:
                    raise RuntimeError("Dashboard returned an unexpected event count")
                body.pop("updated")
                digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                if checksum and checksum != digest:
                    raise RuntimeError("The benchmark dataset or dashboard results changed during the run")
                checksum = digest
                samples.append(duration)
    finally:
        with db.engine.begin() as conn:
            conn.execute(db.sessions.delete().where(db.sessions.c.id == security.token_hash(token)))

    print(json.dumps({
        "events": args.events,
        "requests": len(samples),
        "request_seconds": [round(number, 4) for number in samples],
        "p50_seconds": round(statistics.median(samples), 4),
        "p95_seconds": round(float(np.percentile(samples, 95)), 4),
        "max_seconds": round(max(samples), 4),
        "response_sha256_excluding_updated": checksum,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2))


if __name__ == "__main__":
    main()
