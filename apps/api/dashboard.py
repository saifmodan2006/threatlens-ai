"""PostgreSQL aggregates for the all-time dashboard."""
from sqlalchemy import String, bindparam, text

from . import db


def scoped_query(sql):
    return text(sql).bindparams(*(bindparam(name, type_=String()) for name in ("org", "source", "severity")))


# Daily counters are maintained in the same transaction as the base records.
# Only the timeline is capped. Overall totals and source cardinality are exact.
EVENT_TOTALS = scoped_query("""
    WITH visible_days AS MATERIALIZED (
        SELECT slot, source, events, threats, auth_failures, bytes, anomalies
        FROM dashboard_event_daily
        WHERE org = :org AND (:source IS NULL OR source = :source)
          AND (:severity IS NULL OR severity = :severity) AND events > 0
    ), daily AS (
        SELECT slot, sum(events) AS events, sum(threats) AS threats, sum(auth_failures) AS auth_failures,
               sum(bytes) AS bytes, sum(anomalies) AS anomalies
        FROM visible_days GROUP BY slot ORDER BY slot DESC LIMIT 500
    )
    SELECT coalesce(sum(events), 0) AS events, coalesce(sum(threats), 0) AS threats,
           count(DISTINCT source) AS sources,
           (SELECT coalesce(jsonb_agg(daily ORDER BY slot), '[]'::jsonb) FROM daily) AS timeline
    FROM visible_days
""")

TOP_THREATS = scoped_query("""
    WITH flagged AS MATERIALIZED (
        SELECT e.src_ip, e.asset FROM security_events e
        WHERE e.org = :org AND e.risk > 0 AND (:source IS NULL OR e.source = :source)
          AND (:severity IS NULL OR e.severity = :severity)
    ), origins AS (
        SELECT src_ip AS name, count(*) AS value FROM flagged WHERE src_ip IS NOT NULL
        GROUP BY src_ip ORDER BY value DESC, name LIMIT 8
    ), affected AS (
        SELECT asset AS name, count(*) AS value FROM flagged
        GROUP BY asset ORDER BY value DESC, name LIMIT 8
    )
    SELECT (SELECT coalesce(jsonb_agg(origins ORDER BY value DESC, name), '[]'::jsonb) FROM origins) AS origins,
           (SELECT coalesce(jsonb_agg(affected ORDER BY value DESC, name), '[]'::jsonb) FROM affected) AS affected
""")

# Keep the visible-alert scope narrow. Only the latest eight rows need their evidence JSON.
FINDINGS = scoped_query("""
    WITH visible_alerts AS MATERIALIZED (
        SELECT a.id, a.severity, a.category, a.title, a.created, a.acknowledged
        FROM alerts a
        WHERE a.org = :org AND EXISTS (
            SELECT 1 FROM alert_events l JOIN security_events e ON e.id = l.event
            WHERE l.org = :org AND l.alert = a.id AND e.org = :org AND (:source IS NULL OR e.source = :source)
              AND (:severity IS NULL OR e.severity = :severity)
        )
    ), visible_incidents AS MATERIALIZED (
        SELECT i.status, i.created, i.resolved
        FROM incidents i
        WHERE i.org = :org AND EXISTS (
            SELECT 1 FROM incident_alerts l JOIN visible_alerts a ON a.id = l.alert
            WHERE l.org = :org AND l.incident = i.id
        )
    ), severities AS (
        SELECT severity AS name, count(*) AS value FROM visible_alerts
        GROUP BY severity ORDER BY value DESC, name LIMIT 20
    ), categories AS (
        SELECT category AS name, count(*) AS value FROM visible_alerts
        GROUP BY category ORDER BY value DESC, name LIMIT 20
    ), rules AS (
        SELECT title AS name, count(*) AS value FROM visible_alerts
        GROUP BY title ORDER BY value DESC, name LIMIT 8
    ), resolution AS (
        SELECT substr(resolved, 1, 10) AS name, count(*) AS value FROM visible_incidents
        WHERE resolved IS NOT NULL GROUP BY 1 ORDER BY name DESC LIMIT 30
    ), recent AS (
        SELECT a.* FROM (
            SELECT id FROM visible_alerts ORDER BY created DESC LIMIT 8
        ) latest JOIN alerts a ON a.id = latest.id
    )
    SELECT
        (SELECT count(*) FROM visible_alerts WHERE severity = 'critical') AS critical_alerts,
        count(*) FILTER (WHERE status <> 'resolved') AS active_incidents,
        count(*) FILTER (WHERE status = 'resolved') AS resolved_incidents,
        (SELECT avg(extract(epoch FROM cast(acknowledged AS timestamptz) - cast(created AS timestamptz)))
         FROM (SELECT created, acknowledged FROM visible_alerts WHERE acknowledged IS NOT NULL LIMIT 10000) AS sample) AS ack_seconds,
        (SELECT avg(extract(epoch FROM cast(resolved AS timestamptz) - cast(created AS timestamptz)))
         FROM (SELECT created, resolved FROM visible_incidents WHERE resolved IS NOT NULL LIMIT 10000) AS sample) AS resolve_seconds,
        (SELECT coalesce(jsonb_agg(severities ORDER BY value DESC, name), '[]'::jsonb) FROM severities) AS severity,
        (SELECT coalesce(jsonb_agg(categories ORDER BY value DESC, name), '[]'::jsonb) FROM categories) AS categories,
        (SELECT coalesce(jsonb_agg(rules ORDER BY value DESC, name), '[]'::jsonb) FROM rules) AS rules,
        (SELECT coalesce(jsonb_agg(resolution ORDER BY name), '[]'::jsonb) FROM resolution) AS resolution,
        (SELECT coalesce(jsonb_agg(recent ORDER BY created DESC), '[]'::jsonb) FROM recent) AS recent_alerts
    FROM visible_incidents
""")

GROUPS = text("""
    WITH ranked AS (
        SELECT kind, name, value, row_number() OVER (PARTITION BY kind ORDER BY value DESC, name) AS rank
        FROM dashboard_overview_groups WHERE org = :org AND value > 0
    )
    SELECT kind, jsonb_agg(jsonb_build_object('name', name, 'value', value) ORDER BY rank) AS items
    FROM ranked WHERE rank <= CASE WHEN kind IN ('origins', 'affected', 'rules') THEN 8 ELSE 20 END
    GROUP BY kind
""")

WORKFLOW_STATE = text("""
    WITH visible_incidents AS MATERIALIZED (
        SELECT i.status, i.created, i.resolved
        FROM incidents i
        JOIN LATERAL (
            SELECT 1 FROM incident_alerts l JOIN dashboard_visible_alerts a ON a.alert = l.alert AND a.org = l.org
            WHERE l.org = :org AND l.incident = i.id LIMIT 1
        ) scope ON true
        WHERE i.org = :org
    ), resolution AS (
        SELECT substr(resolved, 1, 10) AS name, count(*) AS value FROM visible_incidents
        WHERE resolved IS NOT NULL GROUP BY 1 ORDER BY name DESC LIMIT 30
    ), recent AS (
        SELECT a.* FROM (
            SELECT alert FROM dashboard_visible_alerts WHERE org = :org ORDER BY created DESC LIMIT 8
        ) latest JOIN alerts a ON a.id = latest.alert
    )
    SELECT coalesce((SELECT value FROM dashboard_overview_groups
                     WHERE org = :org AND kind = 'severity' AND name = 'critical'), 0) AS critical_alerts,
        count(*) FILTER (WHERE status <> 'resolved') AS active_incidents,
        count(*) FILTER (WHERE status = 'resolved') AS resolved_incidents,
        (SELECT avg(extract(epoch FROM cast(acknowledged AS timestamptz) - cast(created AS timestamptz)))
         FROM (
             SELECT a.created, a.acknowledged FROM alerts a
             WHERE a.org = :org AND a.acknowledged IS NOT NULL AND EXISTS (
                 SELECT 1 FROM dashboard_visible_alerts d WHERE d.alert = a.id AND d.org = a.org
             )
             LIMIT 10000
         ) AS sample) AS ack_seconds,
        (SELECT avg(extract(epoch FROM cast(resolved AS timestamptz) - cast(created AS timestamptz)))
         FROM (SELECT created, resolved FROM visible_incidents WHERE resolved IS NOT NULL LIMIT 10000) AS sample) AS resolve_seconds,
        (SELECT coalesce(jsonb_agg(resolution ORDER BY name), '[]'::jsonb) FROM resolution) AS resolution,
        (SELECT coalesce(jsonb_agg(recent ORDER BY created DESC), '[]'::jsonb) FROM recent) AS recent_alerts
    FROM visible_incidents
""")

LATENCY = scoped_query("""
    SELECT avg(extract(epoch FROM cast(processed AS timestamptz) - cast(received AS timestamptz)))
    FROM (
        SELECT processed, received FROM security_events
        WHERE org = :org AND (:source IS NULL OR source = :source) AND (:severity IS NULL OR severity = :severity)
        ORDER BY processed DESC LIMIT 10000
    ) AS sample
""")


def overview(conn, org, source, severity, quality_score):
    params = {"org": org, "source": source or None, "severity": severity or None}

    def seconds(value):
        return round(float(value), 3) if value is not None else None

    totals = dict(conn.execute(EVENT_TOTALS, params).mappings().one())
    timeline = totals.pop("timeline")
    if source or severity:
        # The filtered query resolves evidence at event granularity. Scope the
        # planner setting to this statement because tenant sizes can be skewed.
        with conn.begin_nested() as settings:
            try:
                conn.exec_driver_sql("SET LOCAL enable_nestloop = off")
                findings = dict(conn.execute(FINDINGS, params).mappings().one())
            finally:
                settings.rollback()
        groups = dict(conn.execute(TOP_THREATS, params).mappings().one()) if totals["threats"] else {"origins": [], "affected": []}
    else:
        groups = {kind: [] for kind in ("severity", "categories", "rules", "origins", "affected")}
        groups.update(dict(conn.execute(GROUPS, {"org": org}).all()))
        findings = dict(conn.execute(WORKFLOW_STATE, {"org": org}).mappings().one())
    metrics = {name: int(value) for name, value in totals.items()}
    metrics.update({key: findings.pop(key) for key in ("critical_alerts", "active_incidents", "resolved_incidents")})
    metrics.update(previous_events=None, previous_threats=None, events_per_second=None,
                   assets=conn.execute(text("SELECT count(*) FROM monitored_assets WHERE org = :org"), {"org": org}).scalar_one(),
                   latency_seconds=seconds(conn.execute(LATENCY, params).scalar_one()),
                   ack_seconds=seconds(findings.pop("ack_seconds")),
                   resolve_seconds=seconds(findings.pop("resolve_seconds")), quality=quality_score)
    return {"metrics": metrics, "timeline": timeline, **findings, **groups, "updated": db.now()}
