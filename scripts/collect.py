"""Read a user-selected local telemetry file and upload bounded batches."""
import argparse
import csv
import itertools
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import httpx


def records(path):
    if path.suffix.lower() == ".json":
        with path.open(encoding="utf-8-sig") as stream:
            value = json.load(stream)
        yield from value if isinstance(value,list) else [value]
        return
    with path.open(encoding="utf-8-sig",newline="") as stream:
        if path.suffix.lower() == ".csv":
            yield from csv.DictReader(stream)
        elif path.suffix.lower() in (".jsonl",".ndjson"):
            for line in stream:
                if line.strip():
                    yield json.loads(line)
        else:
            raise ValueError("Use a CSV, JSON or JSON Lines file")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file",type=Path)
    cli.add_argument("--source",required=True)
    cli.add_argument("--url",default="http://127.0.0.1:8080")
    cli.add_argument("--mode",choices=("live","replay","synthetic"),default="live")
    config=cli.parse_args()
    url=urlparse(config.url)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost","127.0.0.1","::1"}):
        cli.error("Use HTTPS for a remote deployment")
    with httpx.Client(base_url=config.url,timeout=30) as client:
        client.post("/api/v1/auth/login",json={"email":os.environ["COLLECTOR_EMAIL"],
                    "password":os.environ["COLLECTOR_PASSWORD"]}).raise_for_status()
        iterator=records(config.file)
        while batch := list(itertools.islice(iterator,200)):
            response=client.post("/api/v1/events/batch",json={"source":config.source,"mode":config.mode,"records":batch})
            response.raise_for_status()
            print(response.json())
        client.post("/api/v1/auth/logout").raise_for_status()


if __name__ == "__main__":
    main()
