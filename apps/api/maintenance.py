"""Run opt-in lifecycle tasks outside the latency-sensitive ingestion worker."""

import logging
import os
import signal
from datetime import datetime, timedelta, timezone
from threading import Event

from sqlalchemy import exists, select

from . import db, delivery, pipeline, security
from .reporting import Report, create_report, next_report_time

logger = logging.getLogger("threatlens.maintenance")
stop = Event()


def retain(now, days, size=500):
    cutoff = (now - timedelta(days=days)).isoformat(timespec="microseconds")
    events, links = db.events.c, db.alert_events.c
    unlinked = ~exists(select(links.event).where(links.event == events.id))
    with db.engine.begin() as conn:
        org = conn.scalar(select(events.org).where(events.processed < cutoff, unlinked)
                          .order_by(events.org, events.processed, events.id).limit(1))
        if org is None:
            return 0
        pipeline.tenant_lock(conn, org)
        keys = list(conn.scalars(select(events.id).where(events.org == org, events.processed < cutoff, unlinked)
                                .order_by(events.processed, events.id).limit(size).with_for_update(skip_locked=True)))
        if not keys:
            return 0
        conn.execute(db.predictions.delete().where(db.predictions.c.org == org, db.predictions.c.event.in_(keys)))
        conn.execute(db.events.delete().where(events.org == org, events.id.in_(keys)))
        return len(keys)


def scheduled(now):
    s = db.schedules.c
    through = now.isoformat(timespec="microseconds")
    with db.engine.connect() as conn:
        keys = list(conn.scalars(select(s.id).where(s.run_at <= through).order_by(s.run_at, s.id).limit(8)))
    completed = 0
    for key in keys:
        try:
            with db.engine.begin() as conn:
                item = conn.execute(select(db.schedules).where(s.id == key, s.run_at <= through)
                                    .with_for_update(skip_locked=True)).mappings().first()
                if not item:
                    continue
                report = Report(kind=item["kind"], format=item["format"], hours=item["interval_hours"])
                create_report(conn, item["org"], report, "scheduler")
                conn.execute(db.schedules.update().where(s.id == key).values(
                    run_at=next_report_time(now, item["interval_hours"]),
                ))
                completed += 1
        except Exception:
            logger.exception("scheduled_report_failed schedule=%s", key)
    return completed


def expire_tokens(now):
    with db.engine.begin() as conn:
        conn.execute(db.password_resets.delete().where(db.password_resets.c.expires <= db.now()))


def run():
    logging.basicConfig(level=logging.INFO)
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    tasks = [expire_tokens]
    if not security.PUBLIC_DEMO:
        tasks.extend((scheduled, delivery.dispatch))
    if os.getenv("DATA_RETENTION_ENABLED", "false").lower() == "true":
        days = int(os.getenv("DATA_RETENTION_DAYS", "30"))
        if not 1 <= days <= 3650:
            raise ValueError("DATA_RETENTION_DAYS must be between 1 and 3650")
        tasks.append(lambda now: retain(now, days))
    while not stop.is_set():
        now = datetime.now(timezone.utc)
        for action in tasks:
            try:
                action(now)
            except Exception:
                logger.exception("maintenance_task_failed task=%s", action.__name__)
        stop.wait(30)


if __name__ == "__main__":
    run()
