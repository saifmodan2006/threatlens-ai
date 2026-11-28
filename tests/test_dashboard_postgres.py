from datetime import datetime, timedelta, timezone

import pytest

from apps.api import analytics, db, pipeline
from apps.api.telemetry import normalize, payload


@pytest.mark.skipif(db.engine.dialect.name != "postgresql", reason="Exercises the PostgreSQL dashboard query")
def test_all_time_dashboard_preserves_linkage_filters_and_metrics():
    with db.engine.connect() as conn, conn.begin() as transaction:
        org = db.insert(conn, db.organizations, name="Dashboard parity fixture")
        other = db.insert(conn, db.organizations, name="Separate fixture workspace")
        first = pipeline.source(conn, org, "First", "synthetic")
        second = pipeline.source(conn, org, "Second", "synthetic")
        foreign = pipeline.source(conn, other, "Foreign", "synthetic")
        start = datetime.now(timezone.utc) - timedelta(days=10)

        def stamp(seconds):
            return (start + timedelta(seconds=seconds)).isoformat(timespec="microseconds")

        def add_event(tenant, source, offset, risk, severity, ip):
            record = normalize({"timestamp": stamp(offset), "category": "auth_failure",
                                "asset": "fixture asset", "src_ip": ip, "bytes": 2})
            return db.insert(conn, db.events, org=tenant, risk=risk, severity=severity,
                             processed=stamp(offset + 1), **payload(record, source, "synthetic", stamp(offset)))

        one = add_event(org, first, 0, 80, "critical", "192.0.2.1")
        two = add_event(org, second, 86400, 10, "low", None)
        three = add_event(other, foreign, 0, 80, "critical", "192.0.2.3")
        unlinked = add_event(org, second, 86401, 0, "informational", None)
        for tenant, event, anomalous in ((org, one, True), (org, two, False), (other, three, True)):
            db.insert(conn, db.predictions, org=tenant, event=event, model="fixture", result={"anomaly_flag": anomalous})

        def add_alert(tenant, offset, severity, acknowledged=None):
            return db.insert(conn, db.alerts, org=tenant, title="Synthetic finding", rule="fixture",
                             version=1, severity=severity, risk=80, category="auth_failure", created=stamp(offset),
                             acknowledged=acknowledged, status="new", evidence={})

        a = add_alert(org, 10, "critical", stamp(15))
        b = add_alert(org, 20, "low")
        outside = add_alert(org, 30, "critical")
        for alert, event in ((a, one), (a, two), (b, two), (outside, three)):
            db.insert(conn, db.alert_events, org=org, alert=alert, event=event)
        for alert, status, end in ((a, "resolved", stamp(22)), (b, "open", None)):
            incident = db.insert(conn, db.incidents, org=org, title="Case", asset="fixture asset", category="auth",
                                 severity="critical", risk=80, created=stamp(12), last_event=stamp(11), status=status, resolved=end)
            db.insert(conn, db.incident_alerts, org=org, incident=incident, alert=alert)
        db.insert(conn, db.jobs, org=org, source=first, submitted=2, rejected=1, accepted=1,
                  duplicates=0, errors=0, created=stamp(10), issues={"fixture": 1})
        db.insert(conn, db.jobs, org=org, source=second, submitted=2, rejected=0, accepted=2,
                  duplicates=0, errors=0, created=stamp(20), issues={})

        def assert_parity():
            for source, severity in ((None, None), (first, None), (second, "low"), (None, "informational"), ("", "")):
                expected = analytics.overview_from_events(conn, org, 0, source, severity)
                actual = analytics.overview(conn, org, 0, source, severity)
                expected.pop("updated")
                actual.pop("updated")
                assert actual == expected

        planner_setting = conn.exec_driver_sql("SHOW enable_nestloop").scalar_one()
        assert_parity()
        recent = analytics.overview(conn, org, 8760)
        assert recent["metrics"]["events"] == 3
        assert recent["metrics"]["active_incidents"] == 1
        assert conn.exec_driver_sql("SHOW enable_nestloop").scalar_one() == planner_setting
        snapshot = analytics.overview(conn, org, 0)
        assert [record["id"] for record in snapshot["recent_alerts"]] == [b, a]
        assert snapshot["timeline"][0]["anomalies"] == 1
        assert snapshot["metrics"]["critical_alerts"] == 1
        assert snapshot["metrics"]["resolved_incidents"] == 1
        assert snapshot["metrics"]["ack_seconds"] == 5
        assert snapshot["metrics"]["resolve_seconds"] == 10
        assert analytics.overview(conn, org, 0, foreign)["metrics"]["events"] == 0

        # Two evidence rows contribute one visible alert. Moving its last valid
        # link across tenants removes it, and restoring the link restores it.
        links = db.alert_events.c
        conn.execute(db.alert_events.delete().where(links.alert == a, links.event == one))
        assert_parity()
        conn.execute(db.alert_events.update().where(links.alert == a).values(event=three))
        assert_parity()
        conn.execute(db.alert_events.update().where(links.alert == a).values(event=two))
        conn.execute(db.alerts.update().where(db.alerts.c.id == a).values(title="Renamed fixture", severity="high"))
        assert_parity()
        conn.execute(db.events.update().where(db.events.c.id == two).values(org=other, source=foreign))
        assert_parity()
        conn.execute(db.events.update().where(db.events.c.id == two).values(org=org, source=second))
        assert_parity()

        prediction = db.insert(conn, db.predictions, org=org, event=unlinked, model="fixture", result={"anomaly_flag": True})
        conn.execute(db.events.update().where(db.events.c.id == unlinked).values(
            source=first, timestamp=stamp(172800), severity="low", risk=10, bytes=7))
        assert_parity()
        conn.execute(db.predictions.update().where(db.predictions.c.id == prediction).values(result={"anomaly_flag": False}))
        assert_parity()
        conn.execute(db.predictions.update().where(db.predictions.c.id == prediction).values(result={"anomaly_flag": True}))
        conn.execute(db.predictions.delete().where(db.predictions.c.id == prediction))
        conn.execute(db.events.delete().where(db.events.c.id == unlinked))
        assert_parity()
        transaction.rollback()
