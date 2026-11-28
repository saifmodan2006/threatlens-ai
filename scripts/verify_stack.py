"""Exercise isolated persistence and recovery through the local Compose stack."""
import subprocess
import time
from datetime import datetime, timezone

import httpx

BASE = "http://127.0.0.1:8080"


def compose(*args):
    subprocess.run(["docker","compose",*args], check=True)


def until(test, timeout=45):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            found = test()
            if found:
                return found
        except httpx.TransportError:
            pass
        time.sleep(.4)
    raise TimeoutError("Verification condition was not met")


def check(client, path, **params):
    response = client.get(path, params=params)
    response.raise_for_status()
    return response.json()


def run():
    with httpx.Client(base_url=BASE, timeout=12) as client:
        until(lambda: client.get("/ready").status_code == 200)
        token = str(time.time_ns())
        account = {"email": f"verify-{token}@example.test", "password": "Local-isolated-verification-" + token, "organization": "Integration verification"}
        client.post("/api/v1/auth/register", json=account).raise_for_status()
        me = check(client, "/api/v1/auth/me")
        row = {"timestamp":datetime.now(timezone.utc).isoformat(), "category":"network_flow","protocol":"tcp",
               "asset":"Smoke-Test-Gateway","bytes":42001,"packets":87,"duration":1.27,"original_id":token}
        records = {"source":"Verification telemetry","mode":"synthetic","records":[row,row,{"timestamp":"bad"}]}
        compose("stop","worker","redis")
        try:
            staged = client.post("/api/v1/events/batch", json=records)
            staged.raise_for_status()
            assert staged.json()["queued"] == 2
            assert check(client, "/api/v1/analytics/data-quality")["pending"] == 2
        finally:
            compose("start","redis","worker")
        results = until(lambda: (q if (q := check(client,"/api/v1/analytics/data-quality"))["pending"] == 0 else None))
        assert [results[k] for k in ("accepted","duplicates","rejected")] == [1,1,1], results
        assert results["score"] == 66.7, results
        found = check(client,"/api/v1/events")["items"][0]
        detail = check(client,"/api/v1/events/"+found["id"])
        assert detail["prediction"]["explanation"] and detail["prediction"]["latency_ms"] >= 0
        compose("restart","postgres","api","worker")
        until(lambda: client.get("/ready").status_code == 200)
        assert check(client,"/api/v1/events/"+found["id"])["details"]["original_id"] == token
        assert check(client,"/api/v1/events/"+found["id"])["bytes"] == 42001
        assert me["role"] == "admin"
        print("Verified outbox delivery during Redis outage, deduplication, live ML explanation and PostgreSQL restart persistence.")


if __name__ == "__main__":
    run()
