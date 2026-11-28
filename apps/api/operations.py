import ipaddress
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from . import analytics, db, pipeline, security
from .main import Actor, DEMO, EventFilters, owned, rows
from .telemetry import CATEGORIES, SEVERITIES, Mode, normalize, synthetic

router = APIRouter()


class Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = Field(None, max_length=24)
    assignee: str | None = Field(None, max_length=254)
    note: str | None = Field(None, max_length=5000)


def change(actor, table, key, data, statuses):
    security.analyst(actor)
    org = actor["org"]
    changes = data.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] not in statuses:
        raise HTTPException(422, "Unsupported status")
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, org)
        item = owned(conn, table, org, key)
        if changes.get("assignee"):
            m, u = db.members.c, db.users.c
            email = changes["assignee"].strip().lower()
            if not conn.scalar(select(u.id).join(db.members, m.user == u.id).where(m.org == org, u.email == email, m.role != "viewer")):
                raise HTTPException(422, "Assign to an analyst or administrator in this workspace")
            changes["assignee"] = email
        if table is db.alerts and changes.get("status") in ("acknowledged", "investigating", "resolved", "false_positive") and not item["acknowledged"]:
            changes["acknowledged"] = db.now()
        if "status" in changes:
            if changes["status"] in ("resolved", "false_positive"):
                changes["resolved"] = item["resolved"] or db.now()
            else:
                changes["resolved"] = None
        if table is db.incidents:
            note = changes.pop("note", None)
            if note:
                db.insert(conn, db.notes, org=org, incident=key, text=note, author=actor["email"], created=db.now())
            if changes.get("assignee") and changes["assignee"] != item["assignee"]:
                db.insert(conn, db.notifications, org=org, title=f'Incident assigned to {changes["assignee"]}'[:180],
                          target=key, severity=item["severity"], created=db.now())
        if changes:
            conn.execute(table.update().where(table.c.org == org, table.c.id == key).values(**changes))
        db.log(conn, org, actor["email"], table.name + ".updated", key)
        return {**item, **changes}


@router.get("/alerts")
def get_alerts(actor: Actor, severity: str | None = None, status: str | None = None,
               limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
    a = db.alerts.c
    conditions = [a.org == actor["org"]]
    if severity:
        conditions.append(a.severity == severity)
    if status:
        conditions.append(a.status == status)
    with db.engine.connect() as conn:
        return db.records(conn, select(db.alerts).where(*conditions).order_by(a.created.desc(), a.id).offset(offset).limit(limit))


@router.get("/alerts/{key}")
def alert(key: str, actor: Actor):
    org = actor["org"]
    with db.engine.connect() as conn:
        item = owned(conn, db.alerts, org, key)
        link = db.incident_alerts.c
        item["incident"] = conn.scalar(select(link.incident).where(link.org == org, link.alert == key))
        return item


@router.patch("/alerts/{key}")
def patch_alert(key: str, data: Patch, actor: Actor):
    return change(actor, db.alerts, key, data, ("new", "acknowledged", "investigating", "resolved", "false_positive"))


def incident_detail(conn, org, key):
    item = owned(conn, db.incidents, org, key)
    links, a = db.incident_alerts.c, db.alerts.c
    item["alerts"] = db.records(conn, select(db.alerts).join(db.incident_alerts, links.alert == a.id)
                               .where(links.org == org, a.org == org, links.incident == key).order_by(a.created))
    item["notes"] = db.records(conn, select(db.notes).where(db.notes.c.org == org, db.notes.c.incident == key).order_by(db.notes.c.created))
    links = db.alert_events.c
    e = db.events.c
    select_keys = select(links.event).where(links.org == org, links.alert.in_([a["id"] for a in item["alerts"]]))
    item["timeline"] = db.records(conn, select(e.id, e.timestamp, e.category, e.severity, e.asset, e.account)
                                  .where(e.org == org, e.id.in_(select_keys)).order_by(e.timestamp, e.id).limit(200))
    return item


@router.get("/incidents")
def get_incidents(actor: Actor, limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
    with db.engine.connect() as conn:
        return rows(conn, db.incidents, actor["org"], offset, limit, db.incidents.c.created)


@router.get("/incidents/{key}")
def get_incident(key: str, actor: Actor):
    with db.engine.connect() as conn:
        return incident_detail(conn, actor["org"], key)


@router.patch("/incidents/{key}")
def patch_incident(key: str, data: Patch, actor: Actor):
    return change(actor, db.incidents, key, data, ("open", "investigating", "resolved"))


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


@router.post("/incidents/{key}/notes")
def add_note(key: str, data: Note, actor: Actor):
    return change(actor, db.incidents, key, Patch(note=data.text), ("open", "investigating", "resolved"))


class CaseMerge(BaseModel):
    source: str = Field(min_length=1, max_length=64)


class CaseSplit(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    alerts: list[str] = Field(min_length=1, max_length=200)


@router.post("/incidents/{key}/merge")
def merge_incident(key: str, data: CaseMerge, actor: Actor):
    security.analyst(actor)
    org = actor["org"]
    if key == data.source:
        raise HTTPException(422, "Select a different source incident")
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, org)
        target = owned(conn, db.incidents, org, key)
        source = owned(conn, db.incidents, org, data.source)
        if target["status"] == "resolved" or source["status"] == "resolved":
            raise HTTPException(409, "Both investigations must be active")
        a = db.incident_alerts.c
        conn.execute(db.incident_alerts.update().where(a.org == org, a.incident == data.source).values(incident=key))
        i = db.incidents.c
        if source["risk"] > target["risk"]:
            conn.execute(db.incidents.update().where(i.org == org, i.id == key).values(risk=source["risk"], severity=source["severity"]))
        conn.execute(db.incidents.update().where(i.org == org, i.id == data.source).values(status="resolved", resolved=db.now()))
        for case, message in ((key, f"Alert evidence merged from {data.source}. Source notes remain on that case."),
                              (data.source, f"Alert evidence moved to {key}.")):
            db.insert(conn, db.notes, org=org, incident=case, author=actor["email"], text=message, created=db.now())
        db.log(conn, org, actor["email"], "incident.merged", key)
        return incident_detail(conn, org, key)


@router.post("/incidents/{key}/split", status_code=201)
def split_incident(key: str, data: CaseSplit, actor: Actor):
    security.analyst(actor)
    org = actor["org"]
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, org)
        source = owned(conn, db.incidents, org, key)
        links, a = db.incident_alerts.c, db.alerts.c
        all_alerts = db.records(conn, select(db.alerts).join(db.incident_alerts, links.alert == a.id)
                                .where(links.org == org, links.incident == key, a.org == org))
        subset = set(data.alerts)
        if source["status"] == "resolved" or not subset < {item["id"] for item in all_alerts}:
            raise HTTPException(422, "Select a proper subset of alerts from an active investigation")
        selected = max((item for item in all_alerts if item["id"] in subset), key=lambda item: item["risk"])
        remainder = max((item for item in all_alerts if item["id"] not in subset), key=lambda item: item["risk"])
        new_case = db.insert(conn, db.incidents, org=org, title=data.title, asset=source["asset"],
                             category="manual", severity=selected["severity"], risk=selected["risk"],
                             created=db.now(), last_event=source["last_event"], status="open")
        conn.execute(db.incident_alerts.update().where(links.org == org, links.incident == key,
                     links.alert.in_(subset)).values(incident=new_case))
        conn.execute(db.incidents.update().where(db.incidents.c.org == org, db.incidents.c.id == key)
                     .values(risk=remainder["risk"],severity=remainder["severity"]))
        db.insert(conn, db.notes, org=org, incident=new_case, author=actor["email"], text=f"Alert evidence split from {key}.", created=db.now())
        db.log(conn, org, actor["email"], "incident.split", new_case)
        return incident_detail(conn, org, new_case)


class NewIncident(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    asset: str = Field(default="Unknown asset", max_length=120)
    severity: Literal["informational", "low", "medium", "high", "critical"] = "medium"


@router.post("/incidents", status_code=201)
def create_incident(data: NewIncident, actor: Actor):
    security.analyst(actor)
    org = actor["org"]
    with db.engine.begin() as conn:
        key = db.insert(conn, db.incidents, org=org, **data.model_dump(), category="manual", risk=0,
                        created=db.now(), last_event=db.now(), status="open")
        db.log(conn, org, actor["email"], "incident.created", key)
        return owned(conn, db.incidents, org, key)


class Asset(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="Service", max_length=40)
    importance: int = Field(default=1, ge=1, le=5)
    identifier: str = Field(default="", max_length=120)
    os: str = Field(default="Unknown", max_length=80)
    status: Literal["active", "paused"] = "active"


@router.get("/assets")
def assets(actor: Actor):
    e, i = db.events.c, db.incidents.c
    with db.engine.connect() as conn:
        items = rows(conn, db.assets, actor["org"], limit=200)
        metrics = {r["asset"]: r for r in db.records(conn, select(e.asset, func.max(e.timestamp).label("last_seen"),
                    func.max(e.risk).label("risk"), func.count().label("events")).where(e.org == actor["org"]).group_by(e.asset))}
        incidents = dict(conn.execute(select(i.asset, func.count()).where(i.org == actor["org"], i.status != "resolved").group_by(i.asset)).all())
    return [{**item, **metrics.get(item["name"], {}), "incidents": incidents.get(item["name"], 0)} for item in items]


@router.get("/assets/{key}")
def asset_detail(key: str, actor: Actor):
    with db.engine.connect() as conn:
        item = owned(conn, db.assets, actor["org"], key)
        e = db.events.c
        item["recent_events"] = db.records(conn, select(db.events).where(e.org == actor["org"], e.asset == item["name"]).order_by(e.timestamp.desc()).limit(25))
        return item


def save_asset(actor, data, key=None):
    security.analyst(actor)
    with db.engine.begin() as conn:
        if key:
            owned(conn, db.assets, actor["org"], key)
            conn.execute(db.assets.update().where(db.assets.c.id == key, db.assets.c.org == actor["org"]).values(**data.model_dump()))
        else:
            key = db.insert(conn, db.assets, org=actor["org"], **data.model_dump())
        db.log(conn, actor["org"], actor["email"], "asset.saved", key)
        return owned(conn, db.assets, actor["org"], key)


@router.post("/assets", status_code=201)
def create_asset(data: Asset, actor: Actor):
    return save_asset(actor, data)


@router.patch("/assets/{key}")
def patch_asset(key: str, data: Asset, actor: Actor):
    return save_asset(actor, data, key)


class Rule(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    category: str = Field(pattern="^(" + "|".join(CATEGORIES) + ")$")
    field: Literal["count", "bytes"] = "count"
    threshold: int = Field(ge=1, le=2147483647)
    window: int = Field(default=120, ge=1, le=86400)
    severity: str = Field(pattern="^(" + "|".join(SEVERITIES) + ")$")
    enabled: bool = True


@router.get("/rules")
def rules(actor: Actor):
    a = db.alerts.c
    with db.engine.connect() as conn:
        hits = {row[0]: (row[1], row[2]) for row in conn.execute(select(a.rule, func.count(),
                 func.count().filter(a.status == "false_positive")).where(a.org == actor["org"]).group_by(a.rule))}
        return [{**rule, "alerts": hits.get(rule["id"], (0, 0))[0], "false_positives": hits.get(rule["id"], (0, 0))[1]}
                for rule in rows(conn, db.rules, actor["org"], limit=200)]


def save_rule(actor, data, key=None):
    security.admin(actor)
    if data.field == "count" and data.threshold > 1000:
        raise HTTPException(422, "Count rules support up to 1,000 evidence records")
    org = actor["org"]
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, org)
        changes = data.model_dump()
        if key:
            version = owned(conn, db.rules, org, key)["version"] + 1
            conn.execute(db.rules.update().where(db.rules.c.org == org, db.rules.c.id == key).values(**changes, version=version))
        else:
            version = 1
            key = db.insert(conn, db.rules, org=org, **changes, version=version)
        db.insert(conn, db.versions, org=org, rule=key, config=changes, version=version, created=db.now())
        db.log(conn, org, actor["email"], "rule.saved", key)
        return owned(conn, db.rules, org, key)


@router.post("/rules", status_code=201)
def create_rule(data: Rule, actor: Actor):
    return save_rule(actor, data)


@router.patch("/rules/{key}")
def patch_rule(key: str, data: Rule, actor: Actor):
    return save_rule(actor, data, key)


@router.post("/rules/{key}/test")
def test_rule(key: str, actor: Actor, limit: int = Query(100, ge=1, le=500)):
    e = db.events.c
    with db.engine.connect() as conn:
        rule = owned(conn, db.rules, actor["org"], key)
        events = db.records(conn, select(db.events).where(e.org == actor["org"], e.category == rule["category"])
                            .order_by(e.timestamp.desc(), e.id).limit(limit))
        hits = [row["id"] for row in events if pipeline.evidence(conn, actor["org"], rule, row)[0]]
        return {"scanned": len(events), "matches": hits, "version": rule["version"]}


class Source(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    mode: Mode = "live"


@router.get("/sources")
def sources(actor: Actor):
    with db.engine.connect() as conn:
        return [{**item, "quality": analytics.quality(conn, actor["org"], item["id"])}
                for item in rows(conn, db.sources, actor["org"], limit=100, order=db.sources.c.created)]


@router.post("/sources", status_code=201)
def source(data: Source, actor: Actor):
    security.analyst(actor)
    with db.engine.begin() as conn:
        pipeline.admission_lock(conn, actor["org"])
        try:
            key = pipeline.source(conn, actor["org"], data.name, data.mode)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        db.log(conn, actor["org"], actor["email"], "source.saved", key)
        return owned(conn, db.sources, actor["org"], key)


class Replay(BaseModel):
    speed: int = Field(default=30, ge=1, le=150)
    records: list[object] | None = Field(None, min_length=1, max_length=1000)
    source: str = Field(default="Synthetic replay", min_length=1, max_length=100)


@router.get("/replay")
def replays(actor: Actor):
    r = db.replays.c
    with db.engine.connect() as conn:
        return db.records(conn, select(r.id, r.source, r.created, r.size, r.cursor, r.speed, r.state)
                          .where(r.org == actor["org"]).order_by(r.created.desc()).limit(20))


@router.post("/replay/start", status_code=202)
def start_replay(data: Replay, actor: Actor):
    security.analyst(actor)
    security.rate(("replay", actor["user"]), 10)
    if data.records is None and not DEMO:
        raise HTTPException(403, "Synthetic replay is disabled")
    org = actor["org"]
    is_synthetic = data.records is None
    records = data.records if not is_synthetic else list(synthetic(360))
    safe = []
    for record in records:
        try:
            safe.append(normalize(record).model_dump(mode="json"))
        except ValueError:
            safe.append({})
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, org)
        r = db.replays.c
        if conn.scalar(select(func.count()).where(r.org == org, r.state.in_(("running", "paused")))) >= 3:
            raise HTTPException(409, "Complete or stop an existing replay before starting another")
        pipeline.admission_lock(conn, org)
        try:
            pipeline.source(conn, org, data.source, "synthetic" if is_synthetic else "replay")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        key = db.insert(conn, db.replays, org=org, source=data.source, size=len(safe), cursor=0, speed=data.speed,
                        created=db.now(), state="running", payload={"records": safe, "synthetic": is_synthetic})
        db.log(conn, org, actor["email"], "replay.started", key)
        return {"id": key, "size": len(safe), "state": "running"}


class ReplayKey(BaseModel):
    id: str = Field(min_length=1, max_length=64)


@router.post("/replay/{action}")
def replay_action(action: Literal["pause", "resume", "stop"], data: ReplayKey, actor: Actor):
    security.analyst(actor)
    target, allowed = {"pause": ("paused", ("running",)), "resume": ("running", ("paused",)),
                       "stop": ("stopped", ("paused", "running"))}[action]
    with db.engine.begin() as conn:
        owned(conn, db.replays, actor["org"], data.id)
        result = conn.execute(db.replays.update().where(db.replays.c.org == actor["org"], db.replays.c.id == data.id,
                              db.replays.c.state.in_(allowed)).values(state=target))
        if not result.rowcount:
            raise HTTPException(409, "Action unavailable in the current replay state")
        db.log(conn, actor["org"], actor["email"], f"replay.{action}", data.id)
        return {"id": data.id, "state": target}


class Indicator(BaseModel):
    kind: Literal["ip", "domain", "hash"]
    value: str = Field(min_length=1, max_length=254)
    attribution: str = Field(min_length=2, max_length=120)
    confidence: int = Field(ge=0, le=100)
    expires: datetime


@router.get("/indicators")
def indicators(actor: Actor):
    with db.engine.connect() as conn:
        return rows(conn, db.indicators, actor["org"], limit=200, order=db.indicators.c.expires)


@router.post("/indicators", status_code=201)
def create_indicator(data: Indicator, actor: Actor):
    security.admin(actor)
    value = data.value.lower().strip()
    if data.expires.tzinfo is None or data.expires <= datetime.now(timezone.utc):
        raise HTTPException(422, "Provide a future expiration with a timezone")
    try:
        if data.kind == "ip":
            value = str(ipaddress.ip_address(value))
        elif not re.fullmatch(r"[a-f0-9]{32}|[a-f0-9]{40}|[a-f0-9]{64}" if data.kind == "hash" else r"[a-z0-9.-]+\.[a-z]{2,63}", value):
            raise ValueError("Invalid indicator")
    except ValueError as exc:
        raise HTTPException(422, "Invalid indicator") from exc
    with db.engine.begin() as conn:
        key = db.insert(conn, db.indicators, org=actor["org"], kind=data.kind, value=value, attribution=data.attribution,
                        confidence=data.confidence, expires=data.expires.astimezone(timezone.utc).isoformat(timespec="microseconds"))
        db.log(conn, actor["org"], actor["email"], "indicator.created", key)
        return owned(conn, db.indicators, actor["org"], key)


@router.get("/geography")
def geography(actor: Actor, hours: int = Query(24, ge=0, le=8760)):
    e = db.events.c
    from .geo import locations
    with db.engine.connect() as conn:
        scope = analytics.event_scope(actor["org"], hours)
        groups = conn.execute(select(e.src_ip, e.mode, func.count()).where(*scope).group_by(e.src_ip, e.mode)).all()
        return locations(groups)


@router.get("/models")
def models(actor: Actor):
    from .ml import load
    loaded = load()
    return [loaded["metadata"]] if loaded else []


@router.get("/models/{key}/metrics")
def model(key: str, actor: Actor):
    values = models(actor)
    if not values or values[0]["version"] != key:
        raise HTTPException(404, "Model unavailable")
    return values[0]


@router.get("/models/drift")
def model_drift(actor: Actor, mode: Mode = "live", hours: int = Query(168, ge=1, le=720)):
    from .ml import FEATURES, features, load
    from .model_drift import compare

    loaded = load()
    metadata = loaded["metadata"] if loaded else {}
    version = metadata.get("version")
    baseline = metadata.get("drift_reference")
    result = {"version": version, "mode": mode, "hours": hours, "rows": 0, "minimum_rows": 200, "diagnostics": []}
    if not baseline:
        return {**result, "status": "reference_unavailable"}
    e = db.events.c
    with db.engine.connect() as conn:
        observations = db.records(conn, select(*(e[name] for name in FEATURES)).where(
            *analytics.event_scope(actor["org"], hours), e.mode == mode, e.category.in_(("network_flow", "outbound")),
            *(e[name].is_not(None) for name in FEATURES),
        ).order_by(e.timestamp.desc(), e.id).limit(5000))
    result["rows"] = len(observations)
    if len(observations) < result["minimum_rows"]:
        return {**result, "status": "insufficient_sample"}
    diagnostics = compare(baseline, dict(zip(FEATURES, features(observations).T)))
    return {**result, "status": "measured", "diagnostics": diagnostics}


@router.get("/predictions")
def predictions(actor: Actor):
    with db.engine.connect() as conn:
        return rows(conn, db.predictions, actor["org"], limit=100, order=db.predictions.c.id)


@router.get("/predictions/{key}/explanation")
def prediction(key: str, actor: Actor):
    with db.engine.connect() as conn:
        return owned(conn, db.predictions, actor["org"], key)


@router.get("/audit")
def audit(actor: Actor):
    security.admin(actor)
    with db.engine.connect() as conn:
        return rows(conn, db.audit, actor["org"], limit=200, order=db.audit.c.created)


class Member(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)
    role: Literal["analyst", "viewer"]


@router.get("/members")
def members(actor: Actor):
    security.admin(actor)
    u, m = db.users.c, db.members.c
    with db.engine.connect() as conn:
        return db.records(conn, select(u.id, u.email, m.role).join(db.members, m.user == u.id).where(m.org == actor["org"]))


@router.post("/members", status_code=201)
def create_member(data: Member, actor: Actor):
    security.admin(actor)
    with db.engine.begin() as conn:
        key = db.insert(conn, db.users, email=data.email.lower(), password=security.hasher.hash(data.password))
        db.insert(conn, db.members, org=actor["org"], user=key, role=data.role)
        db.log(conn, actor["org"], actor["email"], "member.created", key)
        return {"id": key, "email": data.email.lower(), "role": data.role}


class Preference(BaseModel):
    theme: Literal["dark", "light"]


@router.get("/preferences")
def prefs(actor: Actor):
    with db.engine.connect() as conn:
        p = db.preferences.c
        return {"theme": conn.scalar(select(p.theme).where(p.org == actor["org"], p.user == actor["user"])) or "dark"}


@router.patch("/preferences")
def save_prefs(data: Preference, actor: Actor):
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, actor["org"])
        p = db.preferences.c
        existing = conn.execute(db.preferences.update().where(p.org == actor["org"], p.user == actor["user"]).values(theme=data.theme))
        if not existing.rowcount:
            db.insert(conn, db.preferences, org=actor["org"], user=actor["user"], theme=data.theme)
        return data


@router.get("/notifications")
def notifications(actor: Actor):
    from .delivery import allowed_severities
    with db.engine.connect() as conn:
        preference = notification_preference(conn, actor)
        if not preference["in_app"]:
            return []
        r, n = db.notification_reads.c, db.notifications.c
        stmt = select(db.notifications, (r.id.is_not(None)).label("read")).outerjoin(db.notification_reads,
                      (r.notification == n.id) & (r.org == n.org) & (r.user == actor["user"]))
        return db.records(conn, stmt.where(n.org == actor["org"], n.severity.in_(allowed_severities(preference["minimum_severity"])))
                          .order_by(n.created.desc(), n.id).limit(40))


class NotificationPreference(BaseModel):
    minimum_severity: Literal["informational", "low", "medium", "high", "critical"] = "informational"
    in_app: bool = True
    email: bool = False


def notification_preference(conn, actor):
    p = db.notification_preferences.c
    row = conn.execute(select(p.minimum_severity, p.in_app, p.email).where(
        p.org == actor["org"], p.user == actor["user"],
    )).mappings().first()
    return dict(row) if row else NotificationPreference().model_dump()


@router.get("/notification-preferences")
def notification_settings(actor: Actor):
    from .delivery import smtp_configured
    with db.engine.connect() as conn:
        settings = notification_preference(conn, actor)
    return {**settings, "email_available": not security.PUBLIC_DEMO and smtp_configured()}


@router.put("/notification-preferences")
def save_notification_settings(data: NotificationPreference, actor: Actor):
    from .delivery import smtp_configured
    if data.email and not smtp_configured():
        raise HTTPException(422, "Email notifications are not configured")
    p = db.notification_preferences.c
    scope = (p.org == actor["org"], p.user == actor["user"])
    values = {**data.model_dump(), "updated": db.now()}
    with db.engine.begin() as conn:
        m = db.members.c
        conn.execute(select(m.id).where(m.org == actor["org"], m.user == actor["user"]).with_for_update())
        existing = conn.execute(db.notification_preferences.update().where(*scope).values(**values))
        if not existing.rowcount:
            db.insert(conn, db.notification_preferences, org=actor["org"], user=actor["user"], **values)
    return notification_settings(actor)


@router.patch("/notifications/{key}")
def read_notification(key: str, actor: Actor):
    with db.engine.begin() as conn:
        pipeline.tenant_lock(conn, actor["org"])
        owned(conn, db.notifications, actor["org"], key)
        r = db.notification_reads.c
        if not conn.scalar(select(r.id).where(r.org == actor["org"], r.user == actor["user"], r.notification == key)):
            db.insert(conn, db.notification_reads, org=actor["org"], user=actor["user"], notification=key)
        return {"read": True}


class SavedSearch(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    filters: EventFilters


@router.get("/saved-searches")
def saved(actor: Actor):
    s = db.saved_searches.c
    with db.engine.connect() as conn:
        return db.records(conn, select(db.saved_searches).where(s.org == actor["org"], s.user == actor["user"]).order_by(s.name).limit(100))


@router.post("/saved-searches")
def save_search(data: SavedSearch, actor: Actor):
    with db.engine.begin() as conn:
        key = db.insert(conn, db.saved_searches, org=actor["org"], user=actor["user"], name=data.name, filters=data.filters.model_dump(mode="json"))
        return {"id": key}


from .reporting import attach_routes
attach_routes(router, Actor, owned, incident_detail)

