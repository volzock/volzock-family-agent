import logging
import time
from uuid import uuid4

from opentelemetry import metrics, propagate, trace
from psycopg.types.json import Jsonb

from .client import rpc
from .storage import pool


def enqueue(db, target, action, member, payload):
    carrier = {}
    propagate.inject(carrier)
    db.execute(
        """INSERT INTO outbox(id,target,action,member_id,payload,traceparent)
        VALUES(%s,%s,%s,%s,%s,%s)""",
        (uuid4().hex, target, action, member, Jsonb(payload), carrier.get("traceparent")),
    )


def dispatch():
    with pool().connection() as db:
        item = db.execute("""UPDATE outbox SET attempts=attempts+1,available_at=now()+interval '60 seconds'
            WHERE id=(SELECT id FROM outbox WHERE attempts<10 AND available_at<=now()
            ORDER BY available_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""").fetchone()
    if not item:
        return False
    ctx = propagate.extract({"traceparent": item["traceparent"]}) if item["traceparent"] else None
    with trace.get_tracer(__name__).start_as_current_span(
        "outbox.deliver", context=ctx, record_exception=False, set_status_on_exception=False
    ) as span:
        try:
            rpc(item["target"], item["action"], item["member_id"], key=item["id"], **item["payload"])
        except Exception:
            with pool().connection() as db:
                db.execute(
                    "UPDATE outbox SET available_at=now()+make_interval(secs=>power(2,attempts)+random()) WHERE id=%s",
                    (item["id"],),
                )
            span.set_status(trace.StatusCode.ERROR)
            metrics.get_meter("family").create_counter("family_delivery_errors").add(
                1, {"target": item["target"]}
            )
            logging.warning("delivery deferred")
            return False
        with pool().connection() as db:
            db.execute("DELETE FROM outbox WHERE id=%s", (item["id"],))
    return True


def worker(service, stop):
    last = 0
    while not stop.is_set():
        try:
            if service == "notifications" and time.monotonic() - last > 10:
                from .notifications import digests, tick

                with pool().connection() as db:
                    tick(db)
                last = time.monotonic()
                digests()
            if dispatch():
                continue
        except Exception:
            logging.warning("worker unavailable")
        stop.wait(1)
