import json
from collections import defaultdict
from hashlib import sha256
import logging
import os
from datetime import datetime, timedelta
from functools import lru_cache

import redis
from pydantic import ValidationError
from sqlalchemy import bindparam, func, select, text, tuple_, update

from . import db
from .telemetry import SEVERITIES, normalize, payload

log = logging.getLogger("threatlens.pipeline")
STREAM, GROUP = "threatlens:ingestion", "processors"
REDIS_URL = os.getenv("REDIS_URL")
bus = redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=6) if REDIS_URL else None
DEFAULT_RULES = [
    ("Repeated authentication failures", "auth_failure", "count", 5, 120, "high"),
    ("Elevated outbound volume", "outbound", "bytes", 500000, 60, "high"),
    ("Suricata sensor alert", "suricata_alert", "count", 1, 60, "critical"),
    ("Large network flow", "network_flow", "bytes", 240000, 60, "medium"),
]


def tenant_lock(conn, org):
    conn.execute(select(db.organizations.c.id).where(db.organizations.c.id == org).with_for_update(key_share=True)).scalar_one()


def admission_lock(conn, org):
    if conn.dialect.name == "postgresql":
        conn.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(org, 1))))
    else:
        tenant_lock(conn, org)


def defaults(conn, org):
    for name, category, field, threshold, window, severity in DEFAULT_RULES:
        rule = dict(name=name, category=category, field=field, threshold=threshold,
                    window=window, severity=severity, enabled=True, version=1)
        key = db.insert(conn, db.rules, org=org, **rule)
        db.insert(conn, db.versions, org=org, rule=key, version=1, config=rule, created=db.now())


def source(conn, org, name, mode):
    existing = conn.execute(select(db.sources).where(db.sources.c.org == org, db.sources.c.name == name)).mappings().first()
    if existing:
        if existing["mode"] != mode:
            raise ValueError("Source already exists with a different data mode")
        return existing["id"]
    return db.insert(conn, db.sources, org=org, name=name, mode=mode, created=db.now())


def evidence(conn, org, rule, row):
    if rule["field"] == "bytes":
        if (row.get("bytes") or 0) >= rule["threshold"]:
            return [row["id"]], row["bytes"]
        return [], 0
    if rule["threshold"] == 1:
        return [row["id"]], 1
    if row["asset"] == "Unknown asset" or not row["src_ip"]:
        return [], 0
    begin = (datetime.fromisoformat(row["timestamp"]) - timedelta(seconds=rule["window"])).isoformat(timespec="microseconds")
    e = db.events.c
    stmt = select(e.id).where(e.org == org, e.category == row["category"], e.asset == row["asset"],
                             e.src_ip == row["src_ip"], e.source == row["source"],
                             e.timestamp.between(begin, row["timestamp"]))
    if row["account"] is not None:
        stmt = stmt.where(e.account == row["account"])
    replay_session = row["details"].get("replay_session")
    session_field = e.details["replay_session"].as_string()
    stmt = stmt.where(session_field == replay_session if replay_session else session_field.is_(None))
    matches = list(conn.execute(stmt.order_by(e.timestamp.desc(), e.id).limit(rule["threshold"])).scalars())
    return (matches, len(matches)) if len(matches) >= rule["threshold"] else ([], len(matches))


def batch_count_evidence(conn, org, rows, rules):
    if conn.dialect.name != "postgresql":
        return None
    pending = []
    for row in rows:
        if row["asset"] == "Unknown asset" or not row["src_ip"]:
            continue
        for rule in rules[row["category"]]:
            if rule["field"] == "count" and rule["threshold"] > 1:
                begin = (datetime.fromisoformat(row["timestamp"]) - timedelta(seconds=rule["window"])).isoformat(timespec="microseconds")
                pending.append(dict(event_id=row["id"], rule_id=rule["id"], asset=row["asset"], category=row["category"],
                                    address=row["src_ip"], source=row["source"], account=row["account"], lower_time=begin,
                                    upper_time=row["timestamp"], replay=row["details"].get("replay_session"),
                                    threshold=rule["threshold"]))
    result = defaultdict(list)
    if pending:
        # Each correlated lookup stops at its rule threshold and uses the event-time index.
        query = text("""
            SELECT wanted.event_id, wanted.rule_id, matched.id
            FROM jsonb_to_recordset(CAST(:requests AS jsonb)) AS wanted(
                event_id text, rule_id text, asset text, category text, address text, source text, account text,
                lower_time text, upper_time text, replay text, threshold integer
            )
            CROSS JOIN LATERAL (
                SELECT e.id, e.timestamp FROM security_events e
                WHERE e.org = :org AND e.asset = wanted.asset AND e.category = wanted.category
                  AND e.src_ip = wanted.address AND e.source = wanted.source
                  AND e.timestamp BETWEEN wanted.lower_time AND wanted.upper_time
                  AND (wanted.account IS NULL OR e.account = wanted.account)
                  AND e.details ->> 'replay_session' IS NOT DISTINCT FROM wanted.replay
                ORDER BY e.timestamp DESC, e.id
                LIMIT wanted.threshold
            ) AS matched
            ORDER BY wanted.event_id, wanted.rule_id, matched.timestamp DESC, matched.id
        """)
        for event_id, rule_id, matched in conn.execute(query, {"requests": json.dumps(pending), "org": org}):
            result[event_id, rule_id].append(matched)
    return result


class Findings:
    def __init__(self, conn, org, rows):
        self.org = org
        self.window = int(os.getenv("CORRELATION_WINDOW", "900"))
        self.added = []
        self.updated = {}
        self.alerts = []
        self.evidence = []
        self.links = []
        self.notifications = []
        self.cases = defaultdict(list)
        if rows:
            keys = {(row["asset"], row["category"] + ":" + row["mode"]) for row in rows
                    if row["asset"] != "Unknown asset"}
            if keys:
                lower = self.offset(min(row["timestamp"] for row in rows), -self.window)
                upper = self.offset(max(row["timestamp"] for row in rows), self.window)
                i = db.incidents.c
                items = db.records(conn, select(i.id, i.asset, i.category, i.risk, i.severity, i.last_event).where(
                    i.org == org, tuple_(i.asset, i.category).in_(keys),
                    i.status.in_(["open", "investigating"]), i.last_event.between(lower, upper)
                ))
                for item in items:
                    self.cases[item["asset"], item["category"]].append(item)

    @staticmethod
    def offset(timestamp, seconds):
        return (datetime.fromisoformat(timestamp) + timedelta(seconds=seconds)).isoformat(timespec="microseconds")

    def record(self, rule, row, sides, value, asset_importance):
        severity = rule["severity"]
        base = (10, 25, 45, 65, 85)[SEVERITIES.index(severity)]
        extra = min(9, (len(sides) - 1) * 2)
        importance = (asset_importance - 1) * 2
        risk = min(100, base + extra + importance)
        created = db.now()
        alert = db.uid()
        timestamp = row["timestamp"]
        asset = row["asset"]
        category = row["category"] + ":" + row["mode"]
        key = asset, category
        lower, upper = self.offset(timestamp, -self.window), self.offset(timestamp, self.window)
        matching = max((case for case in self.cases[key] if lower <= case["last_event"] <= upper),
                       key=lambda case: (case["last_event"], case["id"]), default=None)
        if matching:
            incident = matching["id"]
            if timestamp > matching["last_event"] or risk > matching["risk"]:
                matching["last_event"] = max(matching["last_event"], timestamp)
                if risk > matching["risk"]:
                    matching.update(risk=risk, severity=severity)
                if "org" not in matching:
                    self.updated[incident] = matching
        else:
            incident = db.uid()
            case = dict(id=incident, org=self.org, title=f'{rule["name"]} on {asset}'[:200], asset=asset,
                        category=category, severity=severity, risk=risk, created=created,
                        last_event=timestamp, status="open")
            self.added.append(case)
            if asset != "Unknown asset":
                self.cases[key].append(case)
            if severity == "critical":
                self.notifications.append(dict(id=db.uid(), org=self.org, title=rule["name"], target=alert,
                                               created=created, severity=severity))
        evidence = {"event_ids": sides, "field": rule["field"], "value": value, "threshold": rule["threshold"],
                    "window_seconds": rule["window"], "asset": asset, "source_ip": row["src_ip"],
                    "risk_factors": {"severity_base": base, "additional_evidence": extra, "asset_importance": importance},
                    "correlation": {"incident_id": incident, "asset": asset, "category_and_mode": category,
                                    "window_seconds": self.window, "matched_existing_incident": bool(matching)}}
        if rule["category"] == "auth_failure":
            evidence["mitre_candidate"] = "T1110"
        self.alerts.append(dict(id=alert, org=self.org, title=rule["name"], rule=rule["id"], version=rule["version"],
                                severity=severity, category=row["category"], risk=risk, created=created, status="new", evidence=evidence))
        self.evidence.extend(dict(id=db.uid(), org=self.org, alert=alert, event=key) for key in set(sides))
        self.links.append(dict(id=db.uid(), org=self.org, incident=incident, alert=alert))
        return risk, severity

    def flush(self, conn):
        db.insert_many(conn, db.incidents, self.added)
        if self.updated:
            i = db.incidents.c
            stmt = db.incidents.update().where(i.id == bindparam("case_id")).values(
                last_event=bindparam("case_time"), risk=bindparam("case_risk"), severity=bindparam("case_severity"))
            conn.execute(stmt, [dict(case_id=case["id"], case_time=case["last_event"], case_risk=case["risk"],
                                     case_severity=case["severity"]) for case in self.updated.values()])
        db.insert_many(conn, db.alerts, self.alerts)
        db.insert_many(conn, db.alert_events, self.evidence)
        db.insert_many(conn, db.incident_alerts, self.links)
        db.insert_many(conn, db.notifications, self.notifications)


@lru_cache(maxsize=1)
def predictor():
    from .ml import load
    return load()


def persist(org, job, rows):
    with db.engine.begin() as conn:
        tenant_lock(conn, org)
        j = db.jobs.c
        previous = conn.execute(select(j.accepted, j.duplicates, j.errors).where(j.org == org, j.id == job)).one()
        if any(previous):
            return 0, 0
        e = db.events.c
        fingerprints = {row["fingerprint"] for row in rows}
        existing = set(conn.execute(select(e.fingerprint).where(e.org == org, e.fingerprint.in_(fingerprints))).scalars())
        fresh = []
        for row in rows:
            if row["fingerprint"] not in existing:
                fresh.append(row)
                existing.add(row["fingerprint"])
        count, duplicates = len(fresh), len(rows) - len(fresh)
        inference_rows = []
        stamp = db.now()
        db.insert_many(conn, db.events, [dict(**row, org=org, processed=stamp, risk=0, severity="informational") for row in fresh])
        active_rules = defaultdict(list)
        for rule in db.records(conn, select(db.rules).where(db.rules.c.org == org, db.rules.c.enabled.is_(True))):
            active_rules[rule["category"]].append(rule)
        looked_up = batch_count_evidence(conn, org, fresh, active_rules)
        importance = dict(conn.execute(select(db.assets.c.name, db.assets.c.importance).where(db.assets.c.org == org)).all())
        indicator = db.indicators.c

        def observables(row):
            return [item for item in (row["src_ip"], row["dst_ip"], row["details"].get("domain"), row["details"].get("file_hash")) if item]

        observed = {value for row in fresh for value in observables(row)}
        by_indicator = db.records(conn, select(db.indicators).where(indicator.org == org, indicator.value.in_(observed),
                                  indicator.expires > db.now()).order_by(indicator.confidence, indicator.id)) if observed else []
        indicators = {item["value"]: item for item in by_indicator}
        findings = Findings(conn, org, [row for row in fresh if active_rules[row["category"]]
                                         or any(value in indicators for value in observables(row))])
        risk_updates = []
        for row in fresh:
            result = (0, "informational")
            for rule in active_rules[row["category"]]:
                if looked_up is not None and rule["field"] == "count" and rule["threshold"] > 1:
                    keys = looked_up.get((row["id"], rule["id"]), [])
                    value = len(keys)
                    if value < rule["threshold"]:
                        keys = []
                else:
                    keys, value = evidence(conn, org, rule, row)
                if keys:
                    result = max(result, findings.record(rule, row, keys, value, importance.get(row["asset"], 1)))
            matches = [indicators[value] for value in observables(row) if value in indicators]
            match = max(matches, key=lambda item: (item["confidence"], item["id"])) if matches else None
            if match:
                rule = dict(id=match["id"], name=f'Trusted indicator match: {match["attribution"]}'[:180],
                            category=row["category"], field="indicator", threshold=1, window=0, severity="high", version=1)
                result = max(result, findings.record(rule, row, [row["id"]], 1, importance.get(row["asset"], 1)))
            if result[0]:
                risk_updates.append(dict(event_id=row["id"], event_risk=result[0], event_severity=result[1]))
            if row["category"] in ("network_flow", "outbound") and (row["mode"] != "live" or os.getenv("ML_LIVE_INFERENCE") == "true"):
                inference_rows.append(row)
        findings.flush(conn)
        model = predictor() if inference_rows else None
        if model:
            from .ml import predict_batch
            prepared = [dict(id=db.uid(), org=org, event=row["id"], model=model["metadata"]["version"], result=prediction)
                        for row, prediction in predict_batch(model, inference_rows)]
            db.insert_many(conn, db.predictions, prepared)
        if fresh:
            stamp = db.now()
            if conn.dialect.name == "postgresql":
                conn.execute(text("""
                    UPDATE security_events e
                    SET processed = :stamp, risk = COALESCE(scores.risk, 0), severity = COALESCE(scores.severity, 'informational')
                    FROM jsonb_array_elements_text(CAST(:ids AS jsonb)) AS accepted(id)
                    LEFT JOIN jsonb_to_recordset(CAST(:scores AS jsonb)) AS scores(event_id text, risk integer, severity text)
                      ON scores.event_id = accepted.id
                    WHERE e.org = :org AND e.id = accepted.id
                """), {"org": org, "stamp": stamp, "ids": json.dumps([item["id"] for item in fresh]),
                       "scores": json.dumps([{"event_id": item["event_id"], "risk": item["event_risk"],
                                              "severity": item["event_severity"]} for item in risk_updates])})
            else:
                if risk_updates:
                    conn.execute(db.events.update().where(e.id == bindparam("event_id")).values(
                        risk=bindparam("event_risk"), severity=bindparam("event_severity")), risk_updates)
                conn.execute(db.events.update().where(e.org == org, e.id.in_([item["id"] for item in fresh])).values(processed=stamp))
        j = db.jobs.c
        conn.execute(update(db.jobs).where(j.id == job, j.org == org, j.accepted + j.duplicates + j.errors == 0)
                     .values(accepted=count, duplicates=duplicates))
    return count, duplicates


def submit(org, actor, name, mode, items, replay=None):
    created = db.now()
    validated, issues = [], {}
    for item in items:
        try:
            validated.append(normalize(item))
        except ValidationError as exc:
            for failure in exc.errors(include_input=False):
                field = ".".join(map(str, failure["loc"])) or "record"
                issues[field] = issues.get(field, 0) + 1
    with db.engine.begin() as conn:
        admission_lock(conn, org)
        if bus:
            j = db.jobs.c
            queued = conn.scalar(select(func.count()).where(j.org == org, j.submitted > j.rejected + j.accepted + j.duplicates + j.errors))
            if queued >= 150:
                raise OverflowError("Ingestion queue is busy. Try again shortly.")
        key = source(conn, org, name, mode)
        job = db.insert(conn, db.jobs, org=org, source=key, submitted=len(items), rejected=len(items)-len(validated),
                        accepted=0, duplicates=0, errors=0, issues=issues, created=created)
        if not replay:
            db.log(conn, org, actor, "ingestion.submitted", job)
        rows = [payload(item, key, mode, created, replay) for item in validated]
        for row in rows:
            row["id"] = sha256((org + row["fingerprint"]).encode()).hexdigest()[:32]
        if bus and rows:
            db.insert(conn, db.outbox, org=org, job=job, created=created, rows=rows)
    result = {}
    if bus and rows:
        result = {"queued": len(rows)}
    elif rows:
        try:
            accepted, duplicates = persist(org, job, rows)
            result = {"accepted": accepted, "duplicates": duplicates}
        except Exception:
            with db.engine.begin() as conn:
                conn.execute(db.jobs.update().where(db.jobs.c.id == job).values(errors=len(rows)))
            raise
    return {"id": job, "submitted": len(items), "rejected": len(items)-len(validated), **result}


def dispatch(limit=8):
    o = db.outbox.c
    with db.engine.begin() as conn:
        items = db.records(conn, select(db.outbox).order_by(o.created, o.id).limit(limit).with_for_update(skip_locked=True))
        if items:
            with bus.pipeline() as batch:
                for item in items:
                    batch.xadd(STREAM, {"org": item["org"], "job": item["job"],
                                        "rows": json.dumps(item["rows"], separators=(",", ":"))})
                batch.execute()
            conn.execute(db.outbox.delete().where(o.id.in_([item["id"] for item in items])))

