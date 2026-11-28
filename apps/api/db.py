import os
from datetime import datetime, timezone
from uuid import uuid4

from dotenv import load_dotenv
from sqlalchemy import (Boolean, Column, Float, ForeignKey, Index, Integer, JSON,
                        MetaData, String, Table, Text, UniqueConstraint, create_engine, event)
from sqlalchemy.dialects.postgresql import JSONB

load_dotenv()
URL = os.getenv("DATABASE_URL") or "sqlite:///./threatlens.db"
engine = create_engine(URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def sqlite_setup(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=8000")

md = MetaData()
document = JSON().with_variant(JSONB(), "postgresql")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def uid():
    return uuid4().hex


def column(name, kind=String, **kw):
    return Column(name, kind, nullable=False, **kw)


def pk():
    return column("id", String(64), primary_key=True)


def tenant():
    return Column("org", String(64), ForeignKey("organizations.id"), nullable=False, index=True)


def table(name, *fields):
    return Table(name, md, pk(), tenant(), *fields)


organizations = Table("organizations", md, pk(), column("name", String(120)))
users = Table("users", md, pk(), column("email", String(254), unique=True), column("password", Text))
members = table("organization_members", Column("user", String(64), ForeignKey("users.id"), nullable=False),
                column("role", String(16)), UniqueConstraint("org", "user"))
sessions = table("user_sessions", Column("user", String(64), ForeignKey("users.id"), nullable=False),
                 column("expires", String(40), index=True))
preferences = table("user_preferences", column("user", String(64)), column("theme", String(10)),
                    UniqueConstraint("org", "user"))
sources = table("data_sources", column("name", String(100)), column("mode", String(12)), column("created", String(40)),
                UniqueConstraint("org", "name"))
events = table("security_events", column("fingerprint", String(64)), column("timestamp", String(40)),
               column("processed", String(40)), column("received", String(40)), column("mode", String(12)),
               Column("source", String(64), ForeignKey("data_sources.id"), nullable=False),
               Column("src_ip", String(45)), Column("dst_ip", String(45)), Column("src_port", Integer),
               Column("dst_port", Integer), Column("bytes", Integer), Column("packets", Integer),
               Column("duration", Float), Column("account", String(120)), column("protocol", String(24)),
               column("category", String(40)), column("asset", String(120)), column("severity", String(16)),
               column("risk", Integer), column("details", document), UniqueConstraint("org", "fingerprint"))
Index("ix_events_org_timestamp", events.c.org, events.c.timestamp)
Index("ix_events_org_asset_category_timestamp", events.c.org, events.c.asset, events.c.category, events.c.timestamp)
Index("ix_events_org_src_category_timestamp", events.c.org, events.c.src_ip, events.c.category, events.c.timestamp)
Index("ix_events_org_processed_id", events.c.org, events.c.processed, events.c.id, postgresql_include=["received"])
rules = table("detection_rules", column("name", String(100)), column("category", String(40)),
              column("field", String(24)), column("threshold", Integer), column("window", Integer),
              column("severity", String(16)), column("enabled", Boolean), column("version", Integer))
versions = table("detection_rule_versions", column("rule", String(64)), column("config", document),
                 column("created", String(40)), column("version", Integer), UniqueConstraint("rule", "version"))
incidents = table("incidents", column("title", String(200)), column("asset", String(120)),
                  column("category", String(40)), column("severity", String(16)), column("risk", Integer),
                  column("created", String(40)), column("last_event", String(40)), column("status", String(24)),
                  Column("resolved", String(40)), Column("assignee", String(254)))
Index("ix_incidents_org_asset_category_timestamp", incidents.c.org, incidents.c.asset, incidents.c.category, incidents.c.last_event)
alerts = table("alerts", column("title", String(180)), column("rule", String(64)),
               column("version", Integer), column("severity", String(16)), column("risk", Integer),
               column("category", String(40)), column("created", String(40)), column("status", String(24)),
               Column("acknowledged", String(40)), Column("resolved", String(40)), Column("assignee", String(254)),
               Column("note", Text), column("evidence", document))
Index("ix_alerts_org_created", alerts.c.org, alerts.c.created)
alert_events = table("alert_events", Column("alert", String(64), ForeignKey("alerts.id"), nullable=False, index=True),
                     Column("event", String(64), ForeignKey("security_events.id"), nullable=False, index=True),
                     UniqueConstraint("alert", "event"))
incident_alerts = table("incident_alerts", Column("incident", String(64), ForeignKey("incidents.id"), nullable=False, index=True),
                        Column("alert", String(64), ForeignKey("alerts.id"), nullable=False, unique=True))
notes = table("incident_notes", column("incident", String(64)), column("author", String(254)),
              column("text", Text), column("created", String(40)))
assets = table("monitored_assets", column("name", String(120)), column("kind", String(40)),
               column("importance", Integer), column("identifier", String(120)), column("os", String(80)),
               column("status", String(16)), UniqueConstraint("org", "name"))
indicators = table("threat_indicators", column("kind", String(12)), column("value", String(254)),
                   column("attribution", String(120)), column("confidence", Integer), column("expires", String(40)),
                   UniqueConstraint("org", "kind", "value"))
jobs = table("ingestion_jobs", column("source", String(64)), column("submitted", Integer), column("rejected", Integer),
             column("accepted", Integer), column("duplicates", Integer), column("errors", Integer),
             column("issues", document), column("created", String(40)))
outbox = table("ingestion_outbox", Column("job", String(64), ForeignKey("ingestion_jobs.id"), nullable=False, unique=True),
               column("created", String(40), index=True), column("rows", document))
replays = table("replay_sessions", column("source", String(64)), column("created", String(40)),
                column("size", Integer), column("cursor", Integer), column("speed", Integer),
                column("state", String(16)), column("payload", document))
models = Table("ml_models", md, pk(), column("created", String(40)), column("metadata", document))
predictions = table("ml_predictions", Column("event", String(64), ForeignKey("security_events.id"), nullable=False, unique=True),
                    column("model", String(64)), column("result", document))
reports = table("reports", column("kind", String(24)), column("format", String(8)), column("created", String(40)),
                column("data", document))
notifications = table("notifications", column("title", String(180)), column("target", String(64)),
                      column("created", String(40)), column("severity", String(16)))
Index("ix_notifications_created", notifications.c.created)
notification_reads = table("notification_reads", column("user", String(64)), column("notification", String(64)),
                           UniqueConstraint("user", "notification"))
notification_preferences = table(
    "notification_preferences", column("user", String(64)), column("minimum_severity", String(16)),
    column("in_app", Boolean), column("email", Boolean), column("updated", String(40)), UniqueConstraint("org", "user"),
)
deliveries = table("notification_deliveries", column("notification", String(64)), column("destination", String(64)),
                   column("attempts", Integer), column("next_attempt", String(40)), column("state", String(16)),
                   UniqueConstraint("notification", "destination"))
schedules = table("report_schedules", column("kind", String(24)), column("format", String(8)),
                  column("interval_hours", Integer), column("run_at", String(40), index=True), column("created", String(40)))
password_resets = Table("password_resets", md, pk(), column("user", String(64), index=True),
                        column("expires", String(40), index=True))
audit = table("audit_logs", column("actor", String(254)), column("action", String(100)),
              column("target", String(64)), column("created", String(40)))
saved_searches = table("saved_searches", column("user", String(64)), column("name", String(80)), column("filters", document))
ai_history = table("ai_history", column("user", String(64)), column("intent", String(32)), column("result", document),
                   column("created", String(40)))


def records(conn, query):
    return [dict(row) for row in conn.execute(query).mappings()]


def insert(conn, relation, **values):
    key = values.pop("id", None) or uid()
    conn.execute(relation.insert().values(id=key, **values))
    return key


def insert_many(conn, relation, rows):
    if not rows:
        return
    if conn.dialect.driver != "psycopg" or len(rows) < 32:
        conn.execute(relation.insert(), rows)
        return
    from psycopg import sql
    from psycopg.types.json import Jsonb

    keys = tuple(rows[0])
    json_fields = [isinstance(relation.c[key].type, JSON) for key in keys]
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(relation.name), sql.SQL(", ").join(map(sql.Identifier, keys))
    )
    with conn.connection.driver_connection.cursor().copy(statement) as stream:
        for row in rows:
            stream.write_row(tuple(Jsonb(row[key]) if is_json else row[key] for key, is_json in zip(keys, json_fields)))


def log(conn, org, actor, action, target):
    insert(conn, audit, org=org, actor=actor, action=action, target=target, created=now())

