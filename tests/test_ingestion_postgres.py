from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pytest

from apps.api import db, pipeline
from apps.api.telemetry import normalize, payload


@pytest.mark.skipif(db.engine.dialect.name != "postgresql", reason="Tests the PostgreSQL batch lookup")
def test_batched_count_evidence_matches_single_lookup():
    with db.engine.connect() as connection, connection.begin() as transaction:
        org = db.insert(connection, db.organizations, name="Count evidence parity fixture")
        first = pipeline.source(connection, org, "Parity fixture", "replay")
        second = pipeline.source(connection, org, "Separate source fixture", "replay")
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for index, (offset, account, source, replay) in enumerate([
            (-121, "analyst", first, "capture"),
            (-120, "analyst", first, "capture"),
            (-2, "analyst", first, "capture"),
            (-2, "analyst", first, "capture"),
            (-1, "another account", first, "capture"),
            (-1, "analyst", second, "capture"),
            (-1, "analyst", first, "separate-capture"),
            (0, "analyst", first, "capture"),
            (0, None, first, "capture"),
            (0, "analyst", first, None),
        ]):
            event = normalize({"timestamp": (start + timedelta(seconds=offset)).isoformat(),
                               "category": "auth_failure", "src_ip": "192.0.2.1", "asset": "Fixture asset",
                               "account": account, "original_id": str(index)})
            rows.append(payload(event, source, "replay", db.now(), replay))
        db.insert_many(connection, db.events, [
            dict(**row, org=org, processed=db.now(), risk=0, severity="informational") for row in rows
        ])
        rule = {"id": "count-rule", "category": "auth_failure", "field": "count", "threshold": 4, "window": 120}
        batch = pipeline.batch_count_evidence(connection, org, rows, defaultdict(list, auth_failure=[rule]))
        for row in rows:
            expected, count = pipeline.evidence(connection, org, rule, row)
            matched = batch.get((row["id"], rule["id"]), [])
            assert (matched if len(matched) >= rule["threshold"] else [], len(matched)) == (expected, count)
        assert len(batch[(rows[7]["id"], rule["id"])]) == 4
        assert batch[(rows[9]["id"], rule["id"])] == [rows[9]["id"]]
        transaction.rollback()
