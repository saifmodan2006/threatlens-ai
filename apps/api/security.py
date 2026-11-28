import hashlib
import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import HTTPException, Request, Response
from sqlalchemy import select

from . import db

COOKIE = "threatlens_session"
PRODUCTION = os.getenv("APP_ENV") == "production"
PUBLIC_DEMO = os.getenv("PUBLIC_DEMO", "false").lower() == "true"
ORIGINS = {item.rstrip("/") for item in os.getenv("APP_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8080,http://127.0.0.1:8080").split(",")}
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
attempts = defaultdict(deque)
lock = Lock()


def rate(key, maximum, window=60):
    with lock:
        clock = time.monotonic()
        if len(attempts) >= 10000 and key not in attempts:
            for stale in [name for name, items in attempts.items() if not items or items[-1] <= clock - 60]:
                attempts.pop(stale, None)
            if len(attempts) >= 10000:
                raise HTTPException(429, "Too many requests")
        bucket = attempts[key]
        while bucket and bucket[0] <= clock - window:
            bucket.popleft()
        if len(bucket) >= maximum:
            raise HTTPException(429, "Too many requests")
        bucket.append(clock)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def principal(token):
    if not token or len(token) > 128:
        return None
    s, m, u, o = db.sessions, db.members, db.users, db.organizations
    query = select(s.c.org, s.c.user, m.c.role, u.c.email, o.c.name).select_from(
        s.join(m, (s.c.org == m.c.org) & (s.c.user == m.c.user)).join(u, s.c.user == u.c.id)
        .join(o, s.c.org == o.c.id)
    ).where(s.c.id == token_hash(token), s.c.expires > db.now())
    with db.engine.connect() as conn:
        row = conn.execute(query).mappings().first()
    if row and PUBLIC_DEMO and (row["name"] != "Demo workspace" or not re.fullmatch(r"demo-[0-9a-f]{12}@example\.test", row["email"])):
        return None
    return dict(row) if row else None


def current(request: Request):
    actor = principal(request.cookies.get(COOKIE))
    if not actor:
        raise HTTPException(401, "Sign in required")
    rate(("api", actor["user"]), 150 if PUBLIC_DEMO else 400)
    return actor


def analyst(actor):
    if actor["role"] == "viewer":
        raise HTTPException(403, "Analyst access required")


def admin(actor):
    if actor["role"] != "admin":
        raise HTTPException(403, "Administrator access required")


def allowed_origin(origin):
    return origin in ORIGINS


def verify(password, encoded):
    try:
        return hasher.verify(encoded or dummy_hash, password) and bool(encoded)
    except (VerificationError, InvalidHashError):
        return False


def session(conn, response: Response, user, org):
    conn.execute(db.sessions.delete().where(db.sessions.c.expires <= db.now()))
    raw = secrets.token_urlsafe(32)
    lifetime = 3600 if PUBLIC_DEMO else 43200
    expires = (datetime.now(timezone.utc) + timedelta(seconds=lifetime)).isoformat(timespec="microseconds")
    db.insert(conn, db.sessions, id=token_hash(raw), user=user, org=org, expires=expires)
    response.set_cookie(COOKIE, raw, max_age=lifetime, secure=PRODUCTION, httponly=True, samesite="lax", path="/")
