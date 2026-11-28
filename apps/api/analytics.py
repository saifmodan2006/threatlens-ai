from datetime import datetime, timedelta, timezone
from statistics import mean

import numpy as np
from sqlalchemy import func, select

from . import db


def bounds(hours, end=None):
    end = end or datetime.now(timezone.utc)
    if not hours:
        return None, end
    return end - timedelta(hours=hours), end


def event_scope(org, hours=0, source=None, severity=None, end=None):
    e = db.events.c
    start, end = bounds(hours, end)
    scope = [e.org == org]
    if start:
        scope.append(e.timestamp.between(start.isoformat(timespec="microseconds"), end.isoformat(timespec="microseconds")))
    if source:
        scope.append(e.source == source)
    if severity:
        scope.append(e.severity == severity)
    return scope


def group(conn, field, conditions, limit=20):
    count = func.count().label("value")
    return db.records(conn, select(field.label("name"), count).where(*conditions)
                      .group_by(field).order_by(count.desc(), field).limit(limit))


def job_totals(conn, org, source):
    j = db.jobs.c
    fields = ("submitted", "rejected", "accepted", "duplicates", "errors")
    scope = [j.org == org]
    if source:
        scope.append(j.source == source)
    return dict(conn.execute(select(*(func.coalesce(func.sum(j[k]), 0).label(k) for k in fields),
                                    func.max(j.created).label("latest")).where(*scope)).mappings().one())


def quality_score(totals):
    usable = totals["accepted"] + totals["duplicates"]
    eligible = usable + totals["errors"] + totals["rejected"]
    return round(usable * 100 / eligible, 1) if eligible else None


def quality(conn, org, source=None):
    j = db.jobs.c
    scope = [j.org == org] + ([j.source == source] if source else [])
    sums = job_totals(conn, org, source)
    sums["score"] = quality_score(sums)
    sums["pending"] = sums["submitted"] - sum(sums[key] for key in ("accepted", "duplicates", "rejected", "errors"))
    sums["validation"] = {}
    for issues in conn.execute(select(j.issues).where(*scope, j.rejected > 0)).scalars():
        for key, count in issues.items():
            sums["validation"][key] = sums["validation"].get(key, 0) + count
    e = db.events.c
    event_filters = [e.org == org] + ([e.source == source] if source else [])
    missing = ("src_ip", "dst_ip", "bytes", "packets", "duration")
    observed = dict(conn.execute(select(func.count().label("retained"),
                            *(func.count().filter(e[key].is_(None)).label(key) for key in missing))
                            .where(*event_filters)).mappings().one())
    sums["retained"] = observed.pop("retained")
    sums["missing"] = observed
    cells = len(missing) * sums["retained"]
    sums["completeness"] = round(100 * (1 - sum(observed.values()) / cells), 1) if cells else None
    return sums


def overview(conn, org, hours=24, source=None, severity=None):
    if conn.dialect.name != "postgresql":
        return overview_from_events(conn, org, hours, source, severity)
    if hours == 0:
        from . import dashboard
        return dashboard.overview(conn, org, source, severity, quality_score(job_totals(conn, org, source)))
    # Fresh tenants can have poor row-count estimates across the nested
    # event/evidence/case joins. Keep the planner setting local to read queries.
    settings = conn.begin_nested()
    try:
        conn.exec_driver_sql("SET LOCAL enable_nestloop = off")
        return overview_from_events(conn, org, hours, source, severity)
    finally:
        settings.rollback()


def overview_from_events(conn, org, hours=24, source=None, severity=None):
    e, a, i = db.events.c, db.alerts.c, db.incidents.c
    filters = event_scope(org, hours, source, severity)
    previous_end = datetime.now(timezone.utc) - timedelta(hours=hours)
    count, threats, sources = conn.execute(
        select(func.count(), func.count().filter(e.risk > 0), func.count(func.distinct(e.source))).where(*filters)).one()
    prev, previous_threats = conn.execute(select(func.count(), func.count().filter(e.risk > 0))
                                         .where(*event_scope(org, hours, source, severity, previous_end))).one() if hours else (None, None)
    visible = select(e.id).where(*filters)
    links = db.alert_events.c
    linked = select(links.alert).where(links.org == org, links.event.in_(visible))
    a_scope = [a.org == org, a.id.in_(linked)]
    i_link = db.incident_alerts.c
    i_scope = [i.org == org, i.id.in_(select(i_link.incident).where(i_link.org == org, i_link.alert.in_(linked)))]
    if hours == 1:
        bucket = (func.substr(e.timestamp, 1, 15).cast(db.String) + "0").label("slot")
    else:
        bucket = func.substr(e.timestamp, 1, 10 if not hours or hours > 48 else 13).label("slot")
    timeline = db.records(conn, select(bucket, func.count().label("events"), func.count().filter(e.risk > 0).label("threats"),
                                       func.count().filter(e.category == "auth_failure").label("auth_failures"),
                                       func.coalesce(func.sum(e.bytes), 0).label("bytes"))
                          .where(*filters).group_by(bucket).order_by(bucket.desc()).limit(500))[::-1]
    p = db.predictions.c
    flagged = select(p.event).where(p.org == org, p.result["anomaly_flag"].as_boolean().is_(True))
    anomaly_counts = dict(conn.execute(select(bucket, func.count()).where(*filters, e.id.in_(flagged)).group_by(bucket)).all())
    for point in timeline:
        point["anomalies"] = anomaly_counts.get(point["slot"], 0)
    resolved_day = func.substr(i.resolved, 1, 10).label("name")
    resolution = db.records(conn, select(resolved_day, func.count().label("value")).where(*i_scope, i.resolved.is_not(None))
                            .group_by(resolved_day).order_by(resolved_day.desc()).limit(30))[::-1]
    recent = db.records(conn, select(db.alerts).where(*a_scope).order_by(a.created.desc()).limit(8))
    critical = conn.scalar(select(func.count()).where(*a_scope, a.severity == "critical"))
    active = conn.scalar(select(func.count()).where(*i_scope, i.status != "resolved"))
    resolved = conn.scalar(select(func.count()).where(*i_scope, i.status == "resolved"))

    def avg_elapsed(rows):
        spans = [(datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() for start, end in rows]
        return round(mean(spans), 3) if spans else None

    latency = avg_elapsed(conn.execute(select(e.received, e.processed).where(*filters).order_by(e.processed.desc()).limit(10000)))
    acknowledge = avg_elapsed(conn.execute(select(a.created, a.acknowledged).where(*a_scope, a.acknowledged.is_not(None)).limit(10000)))
    resolve = avg_elapsed(conn.execute(select(i.created, i.resolved).where(*i_scope, i.resolved.is_not(None)).limit(10000)))
    return {"metrics": {"events": count, "previous_events": prev, "threats": threats, "previous_threats": previous_threats,
                        "events_per_second": round(count / (hours * 3600), 4) if hours else None,
                        "active_incidents": active, "resolved_incidents": resolved, "critical_alerts": critical, "sources": sources,
                        "assets": conn.scalar(select(func.count()).where(db.assets.c.org == org)),
                        "latency_seconds": latency, "ack_seconds": acknowledge, "resolve_seconds": resolve,
                        "quality": quality_score(job_totals(conn, org, source))},
            "timeline": timeline, "severity": group(conn, a.severity, a_scope), "categories": group(conn, a.category, a_scope),
            "origins": group(conn, e.src_ip, [*filters, e.risk > 0, e.src_ip.is_not(None)], 8),
            "affected": group(conn, e.asset, [*filters, e.risk > 0], 8),
            "rules": group(conn, a.title, a_scope, 8), "resolution": resolution, "recent_alerts": recent, "updated": db.now()}


def distributions(conn, org, hours=24, source=None):
    e = db.events.c
    filters = event_scope(org, hours, source)
    rows = conn.execute(select(e.bytes, e.packets, e.duration, e.risk, e.timestamp)
                        .where(*filters).order_by(e.timestamp.desc(), e.id).limit(50000)).all()
    names = ("bytes", "packets", "duration", "risk")
    summary, correlations = {}, []
    for index, name in enumerate(names):
        values = np.array([row[index] for row in rows if row[index] is not None], dtype=float)
        if len(values):
            q1, median, q3, p95 = np.percentile(values, [25, 50, 75, 95])
            hist, edges = np.histogram(values, bins=12)
            std = float(values.std())
            summary[name] = {"count": len(values), "mean": float(values.mean()), "median": float(median),
                             "std": std, "variance": std**2, "min": float(values.min()), "max": float(values.max()),
                             "q1": float(q1), "q3": float(q3), "p95": float(p95), "iqr": float(q3-q1),
                             "iqr_outliers": int(np.count_nonzero((values < q1 - 1.5*(q3-q1)) | (values > q3 + 1.5*(q3-q1)))),
                             "z_outliers": int(np.count_nonzero(abs(values - values.mean()) > 3*std)) if std else 0,
                             "histogram": [{"name": str(round(float(edge), 2)), "value": int(v)} for v, edge in zip(hist, edges)]}
        for other, other_name in enumerate(names):
            pairs = np.array([(row[index], row[other]) for row in rows if row[index] is not None and row[other] is not None], dtype=float)
            coefficient = float(np.corrcoef(pairs.T)[0, 1]) if len(pairs) > 1 and all(pairs.std(axis=0) > 0) else None
            correlations.append({"x": name, "y": other_name, "value": coefficient})
    return {"sample": len(rows), "summary": summary, "correlations": correlations,
            "protocols": group(conn, e.protocol, filters), "categories": group(conn, e.category, filters)}
