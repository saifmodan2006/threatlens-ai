"""Single-use password reset links sent only through configured SMTP."""

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import db, delivery, security

router = APIRouter()
logger = logging.getLogger("threatlens.password_reset")


class ResetRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class ResetConfirmation(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    password: str = Field(min_length=12, max_length=128)


def reset_origin():
    origin = os.getenv("PASSWORD_RESET_ORIGIN", "").rstrip("/")
    parsed = urlsplit(origin)
    if (not security.PUBLIC_DEMO and delivery.smtp_configured() and origin in security.ORIGINS
            and parsed.scheme == "https" and parsed.hostname and not parsed.username
            and not parsed.path and not parsed.query and not parsed.fragment):
        return origin
    return None


def send_reset(email, link):
    try:
        delivery.send_mail(email, "Reset your ThreatLens AI password",
                           f"Use this single-use link within 30 minutes:\n\n{link}\n\nIgnore this message if you did not request it.")
    except (OSError, ValueError, KeyError) as error:
        logger.warning("password_reset_delivery_failed failure=%s", type(error).__name__)


@router.post("/auth/password-reset", status_code=202)
def request_reset(data: ResetRequest, request: Request, background: BackgroundTasks):
    security.rate(("reset-request", request.client.host), 5)
    origin = reset_origin()
    if origin is None:
        raise HTTPException(503, "Password reset delivery is unavailable")
    users, resets = db.users.c, db.password_resets.c
    email = data.email.lower()
    with db.engine.begin() as conn:
        user = conn.scalar(select(users.id).where(users.email == email).with_for_update())
        if user and not email.endswith("@example.test"):
            token = secrets.token_urlsafe(32)
            expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(timespec="microseconds")
            conn.execute(db.password_resets.delete().where(resets.user == user))
            db.insert(conn, db.password_resets, id=security.token_hash(token), user=user, expires=expires)
            background.add_task(send_reset, email, f"{origin}/reset-password#{token}")
    return {"message": "If this email has an account, a reset link will be sent."}


@router.post("/auth/password-reset/confirm", status_code=204)
def confirm_reset(data: ResetConfirmation, request: Request):
    security.rate(("reset-confirm", request.client.host), 10)
    key = security.token_hash(data.token)
    resets = db.password_resets.c
    with db.engine.begin() as conn:
        user = conn.scalar(select(resets.user).where(resets.id == key))
        if user:
            conn.scalar(select(db.users.c.id).where(db.users.c.id == user).with_for_update())
        consumed = conn.scalar(db.password_resets.delete().where(resets.id == key, resets.expires > db.now()).returning(resets.user))
        if not consumed:
            raise HTTPException(400, "Reset link is invalid or expired")
        conn.execute(db.users.update().where(db.users.c.id == user).values(password=security.hasher.hash(data.password)))
        conn.execute(db.sessions.delete().where(db.sessions.c.user == user))
    return Response(status_code=204)
