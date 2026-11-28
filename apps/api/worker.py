import json
import logging
import signal
import socket
import time
from threading import Event

from redis.exceptions import ResponseError, RedisError
from sqlalchemy.exc import SQLAlchemyError

from . import db
from .pipeline import STREAM, GROUP, bus, dispatch, persist, predictor, tenant_lock

stop = Event()
logger = logging.getLogger("threatlens.worker")


def record_failed(key, fields, size):
    delivery = bus.xpending_range(STREAM, GROUP, key, key, 1)
    if not delivery or delivery[0]["times_delivered"] < 4:
        return False
    with db.engine.begin() as conn:
        tenant_lock(conn, fields["org"])
        jobs = db.jobs.c
        failed = conn.execute(db.jobs.update().where(
            jobs.id == fields["job"], jobs.org == fields["org"], jobs.accepted + jobs.duplicates == 0
        ).values(errors=size)).rowcount
    if failed:
        bus.xadd("threatlens:dead_letter", {"job": fields["job"], "org": fields["org"], "stream_id": key}, maxlen=10000)
    return True


def run():
    if bus is None:
        raise RuntimeError("REDIS_URL is required for a separate worker")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    consumer = f"{socket.gethostname()}-{db.uid()[:8]}"
    initialized = False
    reclaim_at = 0
    cursor = "0-0"
    try:
        predictor()
    except Exception:
        logger.exception("model_preload_failed")
    while not stop.is_set():
        try:
            if not initialized:
                try:
                    bus.xgroup_create(STREAM, GROUP, "0-0", mkstream=True)
                except ResponseError as exc:
                    if "BUSYGROUP" not in str(exc):
                        raise
                initialized = True
            dispatch()
            entries = []
            if time.monotonic() >= reclaim_at:
                cursor, entries, *_ = bus.xautoclaim(STREAM, GROUP, consumer, 15000, cursor, count=8)
                reclaim_at = time.monotonic() + 2
            if not entries:
                entries = [pair for _, messages in bus.xreadgroup(GROUP, consumer, {STREAM: ">"}, count=8)
                           for pair in messages]
            if not entries:
                stop.wait(.05)
                continue
            completed = []
            for key, fields in entries:
                if stop.is_set():
                    break
                rows = json.loads(fields["rows"])
                try:
                    accepted, duplicates = persist(fields["org"], fields["job"], rows)
                    logger.info("job=%s accepted=%d duplicates=%d", fields["job"], accepted, duplicates)
                    completed.append(key)
                except Exception:
                    logger.exception("job=%s persist_failed", fields["job"])
                    if record_failed(key, fields, len(rows)):
                        completed.append(key)
            if completed:
                with bus.pipeline() as transaction:
                    transaction.xack(STREAM, GROUP, *completed)
                    transaction.xdel(STREAM, *completed)
                    transaction.execute()
        except (RedisError, SQLAlchemyError):
            logger.exception("worker_dependency_unavailable")
            initialized = False
            stop.wait(2)


if __name__ == "__main__":
    run()
