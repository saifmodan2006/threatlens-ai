"""Maintain exact, transactionally updated daily dashboard counters on PostgreSQL."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

DIMENSIONS = "org, source, severity, slot"
COUNTERS = ("events", "threats", "auth_failures", "bytes", "anomalies")

EVENTS = """
    SELECT e.org, e.source, e.severity, substr(e.timestamp, 1, 10) AS slot,
           count(*) AS events, count(*) FILTER (WHERE e.risk > 0) AS threats,
           count(*) FILTER (WHERE e.category = 'auth_failure') AS auth_failures,
           coalesce(sum(e.bytes), 0) AS bytes, {anomalies} AS anomalies
    FROM {rows} e
    {predictions}
    GROUP BY 1, 2, 3, 4
"""

FLAGGED_JOIN = """
    LEFT JOIN ml_predictions p ON p.org = e.org AND p.event = e.id
         AND (p.result ->> 'anomaly_flag')::boolean IS TRUE
"""

PREDICTIONS = """
    SELECT e.org, e.source, e.severity, substr(e.timestamp, 1, 10) AS slot,
           0 AS events, 0 AS threats, 0 AS auth_failures, 0 AS bytes, count(*) AS anomalies
    FROM {rows} p JOIN security_events e ON e.id = p.event AND e.org = p.org
    WHERE (p.result ->> 'anomaly_flag')::boolean IS TRUE
    GROUP BY 1, 2, 3, 4
"""

OPERATIONS = {
    "insert": (("new_rows", 1),),
    "update": (("old_rows", -1), ("new_rows", 1)),
    "delete": (("old_rows", -1),),
}
RELATIONS = ("security_events", "ml_predictions")


def install_trigger(relation, operation, row_sets):
    query = EVENTS if relation == "security_events" else PREDICTIONS
    signed = []
    for rows, sign in row_sets:
        joins_predictions = relation == "security_events" and operation == "update"
        base = query.format(rows=rows, predictions=FLAGGED_JOIN if joins_predictions else "",
                            anomalies="count(p.event)" if joins_predictions else "0")
        changes = ", ".join(f"{sign} * {column} AS {column}" for column in COUNTERS)
        signed.append(f"SELECT {DIMENSIONS}, {changes} FROM ({base}) AS contribution")
    delta = " UNION ALL ".join(signed)
    amounts = ", ".join(f"sum({column})" for column in COUNTERS)
    increments = ", ".join(f"{column} = daily.{column} + EXCLUDED.{column}" for column in COUNTERS)
    changed = " OR ".join(f"sum({column}) <> 0" for column in COUNTERS)
    name = f"dashboard_{relation}_{operation}"
    op.execute(f"""
        CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO dashboard_event_daily AS daily ({DIMENSIONS}, {', '.join(COUNTERS)})
                SELECT {DIMENSIONS}, {amounts} FROM ({delta}) AS changes
                GROUP BY {DIMENSIONS}
                HAVING {changed}
                ORDER BY {DIMENSIONS}
            ON CONFLICT ({DIMENSIONS}) DO UPDATE SET {increments};
            RETURN NULL;
        END;
        $$
    """)
    references = " ".join(f"{'NEW' if sign > 0 else 'OLD'} TABLE AS {rows}" for rows, sign in row_sets)
    op.execute(f"""
        CREATE TRIGGER {name} AFTER {operation} ON {relation}
        REFERENCING {references} FOR EACH STATEMENT EXECUTE FUNCTION {name}()
    """)


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("LOCK TABLE security_events, ml_predictions IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        CREATE TABLE dashboard_event_daily (
            org varchar(64) NOT NULL REFERENCES organizations(id),
            source varchar(64) NOT NULL,
            severity varchar(16) NOT NULL,
            slot varchar(10) NOT NULL,
            events bigint NOT NULL,
            threats bigint NOT NULL,
            auth_failures bigint NOT NULL,
            bytes bigint NOT NULL,
            anomalies bigint NOT NULL,
            PRIMARY KEY (org, source, severity, slot)
        )
    """)
    backfill = EVENTS.format(rows="security_events", predictions=FLAGGED_JOIN, anomalies="count(p.event)")
    op.execute(f"INSERT INTO dashboard_event_daily ({DIMENSIONS}, {', '.join(COUNTERS)}) {backfill}")
    for relation in RELATIONS:
        for operation, row_sets in OPERATIONS.items():
            install_trigger(relation, operation, row_sets)


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for relation in RELATIONS:
        for operation in OPERATIONS:
            name = f"dashboard_{relation}_{operation}"
            op.execute(f"DROP TRIGGER {name} ON {relation}")
            op.execute(f"DROP FUNCTION {name}()")
    op.drop_table("dashboard_event_daily")
