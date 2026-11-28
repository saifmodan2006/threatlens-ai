import asyncio
import csv
import io
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address, IPv6Address
from typing import Annotated, Literal

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError

from . import analytics, db, pipeline, security
from .telemetry import Mode, synthetic

logger = logging.getLogger("threatlens")
DEMO = os.getenv("DEMO_MODE", "true").lower() == "true"
MAX_BATCH = 1000
DEMO_POSTS = {"/api/v1/auth/demo", "/api/v1/auth/logout", "/api/v1/reports",
              "/api/v1/ai/chat", "/api/v1/ai/incident-summary", "/api/v1/saved-searches"}
DEMO_PATCHES = re.compile(r"/api/v1/(?:alerts|incidents|notifications)/[0-9a-f]{32}")


def validate_deployment():
    https = os.getenv("APP_ORIGINS") and all(url.startswith("https://") for url in security.ORIGINS)
    if security.PUBLIC_DEMO:
        if (not security.PRODUCTION or not DEMO or not https or os.getenv("DEMO_ADMIN_EMAIL")
                or os.getenv("DEMO_ADMIN_PASSWORD") or os.getenv("ALLOW_REGISTRATION", "").lower() == "true"
                or os.getenv("AI_ALLOW_DATA_EGRESS", "").lower() == "true"):
            raise RuntimeError("Public demo requires production HTTPS, isolated demo accounts and disabled registration and AI egress")
    elif security.PRODUCTION and (DEMO or not https):
        raise RuntimeError("Production requires DEMO_MODE=false and explicit HTTPS APP_ORIGINS")


def registration_enabled():
    default = "false" if security.PRODUCTION else "true"
    return not security.PUBLIC_DEMO and (os.getenv("ALLOW_REGISTRATION") or default).lower() == "true"


def create_account(conn, email, password, organization):
    org = db.insert(conn, db.organizations, name=organization)
    user = db.insert(conn, db.users, email=email, password=security.hasher.hash(password))
    db.insert(conn, db.members, org=org, user=user, role="admin")
    pipeline.defaults(conn, org)
    return org, user


@asynccontextmanager
async def lifespan(_):
    validate_deployment()
    email, password = os.getenv("DEMO_ADMIN_EMAIL"), os.getenv("DEMO_ADMIN_PASSWORD")
    if DEMO and email and password:
        with db.engine.begin() as conn:
            if not conn.scalar(select(db.users.c.id).where(db.users.c.email == email.lower())):
                create_account(conn, email.lower(), password, "Demo workspace")
    task = None
    if pipeline.bus is None:
        from .replay import tick
        async def local_replay():
            while True:
                try:
                    await asyncio.to_thread(tick)
                except Exception:
                    logger.exception("local_replay_failed")
                await asyncio.sleep(1)
        task = asyncio.create_task(local_replay())
    try:
        yield
    finally:
        if task:
            task.cancel()


app = FastAPI(title="ThreatLens AI", version="1.0.0", lifespan=lifespan)
app_v1 = "/api/v1"
Actor = Annotated[dict, Depends(security.current)]


@app.middleware("http")
async def protections(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if security.PUBLIC_DEMO:
            path = request.url.path
            allowed = (request.method == "POST" and path in DEMO_POSTS) or (
                request.method == "PATCH" and (path == "/api/v1/preferences" or DEMO_PATCHES.fullmatch(path)))
            if not allowed:
                return JSONResponse({"detail": "This action is unavailable in the public demo"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and not security.allowed_origin(origin):
            return JSONResponse({"detail": "Origin rejected"}, status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "Cross-site request rejected"}, status_code=403)
        maximum = (256 if security.PUBLIC_DEMO else 6 * 1024) * 1024
        length = request.headers.get("content-length")
        if length and (not length.isdecimal() or int(length) > maximum):
            return JSONResponse({"detail": "Request too large"}, status_code=413)
        # Buffer up to the limit even when a client uses chunked transfer encoding.
        chunks = bytearray()
        async for chunk in request.stream():
            chunks.extend(chunk)
            if len(chunks) > maximum:
                return JSONResponse({"detail": "Request too large"}, status_code=413)
        request._body = bytes(chunks)
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                             "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
    return response


@app.exception_handler(RequestValidationError)
async def validation(_, exc):
    return JSONResponse({"detail": [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                                    for item in exc.errors()]}, status_code=422)


@app.exception_handler(IntegrityError)
async def conflict(_, __):
    return JSONResponse({"detail": "That value already exists or conflicts with a related record"}, status_code=409)


@app.exception_handler(RedisError)
async def bus_unavailable(_, __):
    return JSONResponse({"detail": "Ingestion queue unavailable"}, status_code=503)


@app.exception_handler(OverflowError)
async def queue_full(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=429)


def owned(conn, table, org, key):
    result = conn.execute(select(table).where(table.c.org == org, table.c.id == key)).mappings().first()
    if result is None:
        raise HTTPException(404, "Record not found")
    return dict(result)


def rows(conn, table, org, offset=0, limit=100, order=None):
    stmt = select(table).where(table.c.org == org)
    if order is not None:
        stmt = stmt.order_by(order.desc(), table.c.id)
    return db.records(conn, stmt.offset(offset).limit(limit))


def status_dependencies():
    with db.engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    if pipeline.bus:
        pipeline.bus.ping()
    return {"database": db.engine.dialect.name, "stream": "redis" if pipeline.bus else "inline"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/ready")
def ready():
    try:
        return {"status": "ready", **status_dependencies()}
    except Exception:
        return JSONResponse({"status": "unavailable"}, status_code=503)


class Login(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)


class Register(Login):
    organization: str = Field(min_length=2, max_length=120)


@app.post(app_v1 + "/auth/register", status_code=201)
def register(data: Register, request: Request, response: Response):
    security.rate(("register", request.client.host), 8)
    if not registration_enabled():
        raise HTTPException(403, "Self-registration is disabled")
    with db.engine.begin() as conn:
        org, user = create_account(conn, data.email.lower(), data.password, data.organization)
        security.session(conn, response, user, org)
        db.log(conn, org, data.email.lower(), "workspace.created", org)
    return {"name": data.organization, "email": data.email.lower(), "role": "admin", "org": org, "user": user}


@app.post(app_v1 + "/auth/login")
def login(data: Login, request: Request, response: Response):
    security.rate(("login", request.client.host), 14)
    with db.engine.begin() as conn:
        user = conn.execute(select(db.users).where(db.users.c.email == data.email.lower())).mappings().first()
        if not security.verify(data.password, user["password"] if user else None):
            raise HTTPException(401, "Invalid email or password")
        membership = conn.execute(select(db.members).where(db.members.c.user == user["id"]).order_by(db.members.c.org)).mappings().first()
        if not membership:
            raise HTTPException(403, "No workspace membership")
        security.session(conn, response, user["id"], membership["org"])
        org = conn.scalar(select(db.organizations.c.name).where(db.organizations.c.id == membership["org"]))
        db.log(conn, membership["org"], user["email"], "session.created", user["id"])
    return {"name": org, "email": user["email"], "role": membership["role"], "org": membership["org"], "user": user["id"]}


@app.get(app_v1 + "/auth/me")
def me(actor: Actor):
    return {**actor, "demo_enabled": DEMO, "public_demo": security.PUBLIC_DEMO}


@app.get(app_v1 + "/auth/options")
def options():
    from .password_reset import reset_origin
    return {"demo_enabled": DEMO, "registration_enabled": registration_enabled(), "public_demo": security.PUBLIC_DEMO,
            "password_reset_enabled": reset_origin() is not None}


@app.post(app_v1 + "/auth/demo", status_code=201)
def demo(request: Request, response: Response):
    import secrets
    if not DEMO:
        raise HTTPException(404, "Demo is disabled")
    security.rate(("demo", request.client.host), 8)
    email = f"demo-{db.uid()[:12]}@example.test"
    with db.engine.begin() as conn:
        if security.PUBLIC_DEMO:
            if conn.dialect.name == "postgresql":
                conn.execute(text("SELECT pg_advisory_xact_lock(610818)"))
            since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="microseconds")
            recent, total = conn.execute(select(func.count().filter(db.audit.c.created >= since), func.count())
                                         .where(db.audit.c.action == "demo.created")).one()
            if recent >= 60 or total >= 2000:
                raise HTTPException(429, "The public demo has reached its workspace capacity")
        org, user = create_account(conn, email, secrets.token_urlsafe(32), "Demo workspace")
        security.session(conn, response, user, org)
        from .telemetry import ASSETS
        for index, asset in enumerate(ASSETS):
            db.insert(conn, db.assets, org=org, name=asset, kind="Service", identifier=f"198.51.100.{index + 10}",
                      importance=3 if index < 3 else 2, status="active", os="Unknown")
        db.log(conn, org, email, "demo.created", org)
    pipeline.submit(org, email, "Synthetic telemetry", "synthetic", list(synthetic()))
    return {"name": "Demo workspace", "email": email, "role": "admin", "org": org, "user": user}


@app.post(app_v1 + "/auth/logout", status_code=204)
def logout(actor: Actor, request: Request):
    with db.engine.begin() as conn:
        conn.execute(db.sessions.delete().where(db.sessions.c.id == security.token_hash(request.cookies[security.COOKIE])))
        db.log(conn, actor["org"], actor["email"], "session.revoked", actor["user"])
    response = Response(status_code=204)
    response.delete_cookie(security.COOKIE, secure=security.PRODUCTION, httponly=True, samesite="lax", path="/")
    return response


class Batch(BaseModel):
    source: str = Field(min_length=1, max_length=100)
    mode: Mode = "live"
    records: list[object] = Field(min_length=1, max_length=MAX_BATCH)


def ingest(actor, name, mode, items):
    security.analyst(actor)
    security.rate(("ingest", actor["user"]), 240)
    try:
        return pipeline.submit(actor["org"], actor["email"], name, mode, items)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post(app_v1 + "/events/batch", status_code=202)
def batch(data: Batch, actor: Actor):
    return ingest(actor, data.source, data.mode, data.records)


@app.post(app_v1 + "/events", status_code=202)
def single(actor: Actor, record: dict = Body(...), source: str = Query("Authorized API", min_length=1, max_length=100), mode: Mode = "live"):
    return ingest(actor, source, mode, [record])


def read_records(data, filename):
    try:
        content = data.decode("utf-8-sig")
        suffix = filename.lower().rsplit(".", 1)[-1]
        if suffix == "csv":
            records = list(csv.DictReader(io.StringIO(content)))
        elif suffix in ("jsonl", "ndjson"):
            records = [json.loads(line) for line in content.splitlines() if line.strip()]
        elif suffix == "json":
            parsed = json.loads(content)
            records = parsed if isinstance(parsed, list) else [parsed]
        else:
            raise ValueError("Specify a CSV, JSON or JSONL file")
        if not 1 <= len(records) <= MAX_BATCH:
            raise ValueError("Upload between 1 and 1,000 records")
        return records
    except (UnicodeError, ValueError, csv.Error, RecursionError) as exc:
        raise HTTPException(422, "Invalid upload: " + str(exc)) from exc


@app.post(app_v1 + "/sources/upload", status_code=202)
def upload(actor: Actor, file: UploadFile, name: str = Query("Authorized upload", min_length=1, max_length=100), mode: Mode = "live"):
    security.analyst(actor)
    data = file.file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Uploads are limited to 5 MiB")
    return ingest(actor, name, mode, read_records(data, file.filename or ""))


class EventFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: int = Field(default=0, ge=0, le=8760)
    mode: Mode | None = None
    severity: Literal["informational", "low", "medium", "high", "critical"] | None = None
    category: str | None = Field(default=None, max_length=40)
    source: str | None = Field(default=None, max_length=64)
    protocol: str | None = Field(default=None, max_length=24)
    asset: str | None = Field(default=None, max_length=120)
    src_ip: IPv4Address | IPv6Address | None = None
    dst_ip: IPv4Address | IPv6Address | None = None
    dst_port: int | None = Field(default=None, ge=0, le=65535)
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    min_risk: int | None = Field(default=None, ge=0, le=100)
    max_risk: int | None = Field(default=None, ge=0, le=100)
    min_bytes: int | None = Field(default=None, ge=0, le=2_147_483_647)
    search: str | None = Field(default=None, max_length=120)
    sort: Literal["latest", "oldest", "risk"] = "latest"
    offset: int = Field(default=0, ge=0, le=1000000)
    limit: int = Field(default=25, ge=1, le=200)

    @model_validator(mode="after")
    def check_range(self):
        if self.start and self.end and self.start >= self.end:
            raise ValueError("Start must be earlier than end")
        if self.min_risk is not None and self.max_risk is not None and self.min_risk > self.max_risk:
            raise ValueError("Minimum risk cannot exceed maximum risk")
        return self


def event_query(actor, f):
    e = db.events.c
    filters = analytics.event_scope(actor["org"], f.hours, f.source, f.severity)
    for name in ("category", "protocol", "mode", "asset", "dst_port"):
        value = getattr(f, name)
        if value is not None and value != "":
            filters.append(e[name] == value)
    for name in ("src_ip", "dst_ip"):
        value = getattr(f, name)
        if value is not None:
            filters.append(e[name] == str(value))
    if f.start is not None:
        filters.append(e.timestamp >= f.start.astimezone(timezone.utc).isoformat(timespec="microseconds"))
    if f.end is not None:
        filters.append(e.timestamp < f.end.astimezone(timezone.utc).isoformat(timespec="microseconds"))
    if f.min_risk is not None:
        filters.append(e.risk >= f.min_risk)
    if f.max_risk is not None:
        filters.append(e.risk <= f.max_risk)
    if f.min_bytes is not None:
        filters.append(e.bytes >= f.min_bytes)
    if f.search:
        filters.append(or_(*(e[key].icontains(f.search, autoescape=True) for key in ("asset", "id", "src_ip", "dst_ip", "account", "category"))))
    order = {"latest": e.timestamp.desc(), "oldest": e.timestamp.asc(), "risk": e.risk.desc()}[f.sort]
    return filters, select(db.events).where(*filters).order_by(order, e.id)


@app.get(app_v1 + "/events")
def get_events(actor: Actor, f: Annotated[EventFilters, Query()]):
    filters, stmt = event_query(actor, f)
    with db.engine.connect() as conn:
        total = conn.scalar(select(func.count()).where(*filters))
        return {"total": total, "items": db.records(conn, stmt.offset(f.offset).limit(f.limit))}


@app.get(app_v1 + "/events/export")
def event_export(actor: Actor, f: Annotated[EventFilters, Query()]):
    from .reporting import csv_response
    _, stmt = event_query(actor, f)
    with db.engine.connect() as conn:
        return csv_response("threatlens-events", db.records(conn, stmt.limit(10000)))


@app.get(app_v1 + "/events/export.json")
def event_export_json(actor: Actor, f: Annotated[EventFilters, Query()]):
    from .reporting import attachment
    _, stmt = event_query(actor, f)
    with db.engine.connect() as conn:
        return attachment(json.dumps(db.records(conn, stmt.limit(10000)), indent=2), "threatlens-events", "json", "application/json")


@app.get(app_v1 + "/events/{key}")
def event_detail(key: str, actor: Actor):
    org = actor["org"]
    with db.engine.connect() as conn:
        event = owned(conn, db.events, org, key)
        ae, ia = db.alert_events.c, db.incident_alerts.c
        event["alerts"] = list(conn.execute(select(ae.alert).where(ae.org == org, ae.event == key)).scalars())
        event["incidents"] = list(conn.execute(select(ia.incident).where(ia.org == org, ia.alert.in_(event["alerts"]))).scalars())
        event["prediction"] = conn.scalar(select(db.predictions.c.result).where(db.predictions.c.org == org, db.predictions.c.event == key))
        event["source_info"] = owned(conn, db.sources, org, event["source"])
        return event


@app.get(app_v1 + "/analytics/overview")
def overview(actor: Actor, hours: int = Query(24, ge=0, le=8760), source: str | None = None, severity: str | None = None):
    with db.engine.connect() as conn:
        if hours == 0 and conn.dialect.name == "postgresql":
            conn = conn.execution_options(isolation_level="REPEATABLE READ")
        return analytics.overview(conn, actor["org"], hours, source, severity)


@app.get(app_v1 + "/analytics/distributions")
@app.get(app_v1 + "/analytics/correlations")
def stats(actor: Actor, hours: int = Query(24, ge=0, le=8760), source: str | None = None):
    with db.engine.connect() as conn:
        return analytics.distributions(conn, actor["org"], hours, source)


@app.get(app_v1 + "/analytics/data-quality")
def data_quality(actor: Actor, source: str | None = None):
    with db.engine.connect() as conn:
        return analytics.quality(conn, actor["org"], source)


@app.get(app_v1 + "/analytics/{section}")
def analytics_section(section: Literal["timeline", "severity", "categories", "assets"], actor: Actor,
                      hours: int = Query(24, ge=0, le=8760), source: str | None = None):
    with db.engine.connect() as conn:
        result = analytics.overview(conn, actor["org"], hours, source)
        return result["affected" if section == "assets" else section]


@app.get(app_v1 + "/system/status")
def system_status(actor: Actor):
    with db.engine.connect() as conn:
        result = {"status": "healthy", **status_dependencies(), "updated": db.now(),
                  "jobs": rows(conn, db.jobs, actor["org"], limit=15, order=db.jobs.c.created)}
    return result


@app.websocket("/ws/{channel}")
async def stream(websocket: WebSocket, channel: str):
    token = websocket.cookies.get(security.COOKIE)
    origin = websocket.headers.get("origin")
    if channel not in ("events", "alerts", "system") or (origin and not security.allowed_origin(origin)):
        await websocket.close(code=1008)
        return
    actor = await asyncio.to_thread(security.principal, token)
    if not actor:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    table = {"events": db.events, "alerts": db.alerts, "system": db.jobs}[channel]
    stamp = table.c.processed if channel == "events" else table.c.created

    def last():
        with db.engine.connect() as conn:
            return conn.scalar(select(func.max(stamp)).where(table.c.org == actor["org"]))

    previous = object()
    try:
        while True:
            if not await asyncio.to_thread(security.principal, token):
                await websocket.close(code=1008)
                return
            current = await asyncio.to_thread(last)
            if current != previous:
                await websocket.send_json({"channel": channel, "updated": current})
                previous = current
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=3)
            except TimeoutError:
                pass
    except WebSocketDisconnect:
        return


from .operations import router
from .password_reset import router as reset_router

app.include_router(router, prefix=app_v1)
app.include_router(reset_router, prefix=app_v1)

