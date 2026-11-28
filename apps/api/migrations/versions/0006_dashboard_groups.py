"""Maintain exact group totals and alert visibility for unfiltered all-time reads."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

ROW_SETS = {
    "insert": (("new_rows", 1),),
    "update": (("old_rows", -1), ("new_rows", 1)),
    "delete": (("old_rows", -1),),
}
ALERT_GROUPS = """
    SELECT r.org, facet.kind, facet.name
    FROM {rows} r
    CROSS JOIN LATERAL (VALUES ('severity', r.severity), ('categories', r.category), ('rules', r.title)) facet(kind, name)
"""
THREAT_GROUPS = """
    SELECT r.org, facet.kind, facet.name
    FROM {rows} r
    CROSS JOIN LATERAL (VALUES ('origins', r.src_ip), ('affected', r.asset)) facet(kind, name)
    WHERE r.risk > 0 AND facet.name IS NOT NULL
"""
VISIBLE = """
    SELECT a.id AS alert, a.org, a.severity, a.category, a.title, a.created
    FROM alerts a
    WHERE {scope} EXISTS (
        SELECT 1 FROM alert_events l JOIN security_events e ON e.id = l.event AND e.org = l.org
        WHERE l.alert = a.id AND l.org = a.org
    )
"""
GROUP_SOURCES = {"dashboard_visible_alerts": ALERT_GROUPS, "security_events": THREAT_GROUPS}


def install_trigger(name, relation, operation, body):
    references = " ".join(f"{'NEW' if sign > 0 else 'OLD'} TABLE AS {rows}"
                          for rows, sign in ROW_SETS[operation])
    op.execute(f"""
        CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            {body}
            RETURN NULL;
        END;
        $$
    """)
    op.execute(f"""
        CREATE TRIGGER {name} AFTER {operation} ON {relation}
            REFERENCING {references} FOR EACH STATEMENT EXECUTE FUNCTION {name}()
    """)


def group_delta(query, operation):
    pieces = []
    for rows, sign in ROW_SETS[operation]:
        dimensions = query.format(rows=rows)
        pieces.append(f"SELECT org, kind, name, {sign} * count(*) AS delta FROM ({dimensions}) d GROUP BY org, kind, name")
    changes = " UNION ALL ".join(pieces)
    return f"""
        INSERT INTO dashboard_overview_groups AS totals (org, kind, name, value)
            SELECT org, kind, name, sum(delta) FROM ({changes}) changed
            GROUP BY org, kind, name HAVING sum(delta) <> 0 ORDER BY org, kind, name
        ON CONFLICT (org, kind, name) DO UPDATE SET value = totals.value + EXCLUDED.value;
    """


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("LOCK TABLE security_events, alerts, alert_events IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        CREATE TABLE dashboard_visible_alerts (
            alert varchar(64) PRIMARY KEY REFERENCES alerts(id) ON DELETE CASCADE,
            org varchar(64) NOT NULL,
            severity varchar(16) NOT NULL,
            category varchar(40) NOT NULL,
            title varchar(180) NOT NULL,
            created varchar(40) NOT NULL
        )
    """)
    op.execute("CREATE INDEX ix_dashboard_visible_alerts_recent ON dashboard_visible_alerts (org, created DESC) INCLUDE (alert)")
    op.execute("""
        CREATE INDEX ix_dashboard_ack_samples ON alerts (org, id) INCLUDE (created, acknowledged)
            WHERE acknowledged IS NOT NULL
    """)
    op.execute("""
        CREATE TABLE dashboard_overview_groups (
            org varchar(64) NOT NULL REFERENCES organizations(id),
            kind varchar(12) NOT NULL,
            name text NOT NULL,
            value bigint NOT NULL,
            PRIMARY KEY (org, kind, name)
        );
    """)
    op.execute("INSERT INTO dashboard_visible_alerts (alert, org, severity, category, title, created) " +
               VISIBLE.format(scope=""))
    for relation, query in GROUP_SOURCES.items():
        dimensions = query.format(rows=relation)
        op.execute(f"""
            INSERT INTO dashboard_overview_groups (org, kind, name, value)
                SELECT org, kind, name, count(*) FROM ({dimensions}) d GROUP BY org, kind, name
        """)
        for operation in ROW_SETS:
            install_trigger(f"dashboard_groups_{relation}_{operation}", relation, operation, group_delta(query, operation))

    eligible = VISIBLE.format(scope="a.id = ANY(affected) AND ")
    op.execute(f"""
        CREATE FUNCTION dashboard_refresh_alerts(affected varchar[]) RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            IF cardinality(affected) = 0 THEN
                RETURN;
            END IF;

            PERFORM a.id FROM alerts a WHERE a.id = ANY(affected) ORDER BY a.id FOR NO KEY UPDATE;
            WITH eligible AS MATERIALIZED ({eligible}),
            removed AS (
                DELETE FROM dashboard_visible_alerts d WHERE d.alert = ANY(affected)
                AND NOT EXISTS (SELECT 1 FROM eligible a WHERE a.alert = d.alert)
            )
            INSERT INTO dashboard_visible_alerts AS d (alert, org, severity, category, title, created)
                SELECT alert, org, severity, category, title, created FROM eligible ORDER BY alert
            ON CONFLICT (alert) DO UPDATE SET
                org=EXCLUDED.org, severity=EXCLUDED.severity, category=EXCLUDED.category,
                title=EXCLUDED.title, created=EXCLUDED.created
            WHERE (d.org, d.severity, d.category, d.title, d.created) IS DISTINCT FROM
                  (EXCLUDED.org, EXCLUDED.severity, EXCLUDED.category, EXCLUDED.title, EXCLUDED.created);
        END;
        $$;
    """)
    for operation, row_sets in ROW_SETS.items():
        affected = " UNION ".join(f"SELECT alert FROM {rows}" for rows, _ in row_sets)
        install_trigger(f"dashboard_alert_link_{operation}", "alert_events", operation,
                        f"PERFORM dashboard_refresh_alerts(ARRAY({affected}));")
    install_trigger("dashboard_alert_metadata", "alerts", "update", """
        PERFORM dashboard_refresh_alerts(ARRAY(
            SELECT n.id FROM new_rows n JOIN old_rows o ON o.id = n.id
            WHERE (n.org, n.severity, n.category, n.title, n.created) IS DISTINCT FROM
                  (o.org, o.severity, o.category, o.title, o.created)
        ));
    """)
    install_trigger("dashboard_event_tenant", "security_events", "update", """
        PERFORM dashboard_refresh_alerts(ARRAY(
            SELECT DISTINCT l.alert FROM new_rows n JOIN old_rows o ON o.id = n.id
            JOIN alert_events l ON l.event = n.id WHERE n.org <> o.org
        ));
    """)


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    triggers = [("dashboard_alert_metadata", "alerts"), ("dashboard_event_tenant", "security_events")]
    triggers.extend((f"dashboard_alert_link_{verb}", "alert_events") for verb in ROW_SETS)
    triggers.extend((f"dashboard_groups_{relation}_{verb}", relation)
                    for relation in GROUP_SOURCES for verb in ROW_SETS)
    for name, relation in triggers:
        op.execute(f"DROP TRIGGER {name} ON {relation}")
        op.execute(f"DROP FUNCTION {name}()")
    op.execute("DROP FUNCTION dashboard_refresh_alerts(varchar[])")
    op.drop_table("dashboard_overview_groups")
    op.drop_table("dashboard_visible_alerts")
    op.drop_index("ix_dashboard_ack_samples", table_name="alerts")
