"""Operator-configured email and authenticated webhook delivery."""

import hmac
import json
import logging
import os
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit

import httpx
from sqlalchemy import and_, case, or_, select

from . import db

logger = logging.getLogger("threatlens.delivery")
SEVERITIES = ("informational", "low", "medium", "high", "critical")


def allowed_severities(minimum):
    return SEVERITIES[SEVERITIES.index(minimum):]


def smtp_configured():
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))


def send_mail(recipient, subject, body):
    message = EmailMessage()
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=5) as client:
        client.starttls(context=ssl.create_default_context())
        if username := os.getenv("SMTP_USERNAME"):
            client.login(username, os.environ["SMTP_PASSWORD"])
        client.send_message(message)


def webhook_config():
    endpoint = os.getenv("NOTIFICATION_WEBHOOK_URL", "")
    org = os.getenv("NOTIFICATION_WEBHOOK_ORG", "")
    secret = os.getenv("NOTIFICATION_WEBHOOK_SECRET", "")
    if not endpoint or not org or len(secret) < 32:
        return None
    url = urlsplit(endpoint)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment:
        raise ValueError("Webhook requires an operator-configured HTTPS URL")
    return endpoint, org, secret


def send_webhook(config, item):
    url, _, secret = config
    body = json.dumps({"id": item["id"], "type": "security-notification",
                       "severity": item["severity"], "created": item["created"]}, separators=(",", ":")).encode()
    signature = hmac.digest(secret.encode(), body, "sha256").hex()
    with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
        response = client.post(url, content=body, headers={"Content-Type": "application/json",
                               "X-ThreatLens-Signature": f"sha256={signature}", "Idempotency-Key": item["id"]})
        response.raise_for_status()


def pending(conn, now, config):
    n, d = db.notifications.c, db.deliveries.c
    p, u, m = db.notification_preferences.c, db.users.c, db.members.c
    cutoff = (now - timedelta(hours=24)).isoformat(timespec="microseconds")
    instant = now.isoformat(timespec="microseconds")
    waiting = or_(d.id.is_(None), and_(d.state == "pending", d.next_attempt <= instant))
    fields = [n.id, n.org, n.severity, n.created, d.id.label("delivery"), d.attempts]
    if smtp_configured():
        source = db.notifications.join(db.notification_preferences, and_(p.org == n.org, p.updated <= n.created, p.email))
        source = source.join(db.members, and_(m.org == n.org, m.user == p.user)).join(db.users, u.id == p.user)
        source = source.outerjoin(db.deliveries, and_(d.org == n.org, d.notification == n.id, d.destination == p.user))
        severity = {name: index for index, name in enumerate(SEVERITIES)}
        email = select(*fields, p.user.label("destination"), u.email).select_from(source).where(
            waiting, n.created >= cutoff, u.email.not_like("%@example.test"),
            case(severity, value=n.severity) >= case(severity, value=p.minimum_severity),
        ).order_by(n.created, n.id).limit(8)
        yield from db.records(conn, email)
    if config:
        source = db.notifications.outerjoin(db.deliveries, and_(d.org == n.org, d.notification == n.id, d.destination == "webhook"))
        webhook = select(*fields).select_from(source).where(waiting, n.org == config[1], n.created >= cutoff,
                                                           n.severity.in_(("high", "critical"))).order_by(n.created, n.id).limit(8)
        for item in db.records(conn, webhook):
            yield {**item, "destination": "webhook"}


def dispatch(now):
    config = webhook_config()
    if not config and not smtp_configured():
        return
    with db.engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            from sqlalchemy import text
            if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(610819)")):
                return
        for item in pending(conn, now, config):
            attempts = (item["attempts"] or 0) + 1
            try:
                if item["destination"] == "webhook":
                    send_webhook(config, item)
                else:
                    send_mail(item["email"], "ThreatLens AI workspace notification",
                              f"A {item['severity']} notification is available. Sign in to your workspace to review it.")
                state = "delivered"
            except (OSError, ValueError, KeyError, httpx.HTTPError) as error:
                state = "failed" if attempts >= 3 else "pending"
                logger.warning("notification_delivery_failed channel=%s failure=%s",
                               "webhook" if item["destination"] == "webhook" else "email", type(error).__name__)
            values = {"attempts": attempts, "state": state,
                      "next_attempt": (now + timedelta(minutes=2 ** attempts)).isoformat(timespec="microseconds")}
            if item["delivery"]:
                conn.execute(db.deliveries.update().where(db.deliveries.c.id == item["delivery"]).values(**values))
            else:
                db.insert(conn, db.deliveries, org=item["org"], notification=item["id"],
                          destination=item["destination"], **values)
