import logging
import signal
from threading import Event

from sqlalchemy import select

from . import db, pipeline

stop = Event()
logger = logging.getLogger("threatlens.replay")


def tick():
    with db.engine.connect() as conn:
        sessions = db.records(conn, select(db.replays).where(db.replays.c.state == "running").limit(12))
    for item in sessions:
        start = item["cursor"]
        end = min(item["size"], start + item["speed"])
        pipeline.submit(item["org"], "replay", item["source"], "synthetic" if item["payload"]["synthetic"] else "replay",
                        item["payload"]["records"][start:end], replay=item["id"])
        with db.engine.begin() as conn:
            conn.execute(db.replays.update().where(db.replays.c.id == item["id"], db.replays.c.cursor == start,
                                                      db.replays.c.state == "running")
                         .values(cursor=end, state="complete" if end == item["size"] else "running"))


def run():
    logging.basicConfig(level=logging.INFO)
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    while not stop.is_set():
        try:
            tick()
        except Exception:
            logger.exception("replay_tick_failed")
        stop.wait(1)


if __name__ == "__main__":
    run()
