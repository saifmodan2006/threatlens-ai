import csv
import io
import json
from typing import Literal

from fastapi import HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import analytics, db, security


def safe_cell(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def csv_response(name, records):
    output = io.StringIO()
    if records:
        fields = list(dict.fromkeys(field for row in records for field in row))
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: safe_cell(v) for k, v in row.items()} for row in records)
    return attachment(output.getvalue(), name, "csv", "text/csv; charset=utf-8")


def attachment(data, name, format, media):
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}.{format}"'})


class Report(BaseModel):
    kind: Literal["security", "quality", "incident", "assets", "models"] = "security"
    format: Literal["csv", "json", "xlsx", "pdf"] = "pdf"
    hours: int = Field(24, ge=0, le=8760)
    incident: str | None = Field(None, max_length=64)


class Question(BaseModel):
    intent: Literal["summary", "critical", "assets", "rules", "incident", "quality"] = "summary"
    incident: str | None = Field(None, max_length=64)
    hours: int = Field(24, ge=0, le=8760)


def attach_routes(router, Actor, owned, rows, incident_detail):
    @router.post("/ai/chat")
    @router.post("/ai/incident-summary")
    def chat(data: Question, actor: Actor):
        security.rate(("analyst", actor["user"]), 30)
        org = actor["org"]
        ref = []
        metrics = {}
        with db.engine.connect() as conn:
            if data.intent not in ("incident", "quality") and not data.incident:
                overview = analytics.overview(conn, org, data.hours)
                metrics = overview["metrics"]
                ref = [{"type": "alert", "id": item["id"]} for item in overview["recent_alerts"][:4]]
            if data.intent == "incident" or data.incident:
                if not data.incident:
                    raise HTTPException(422, "Select an incident")
                found = incident_detail(conn, org, data.incident)
                answer = (f'Incident {found["id"]} has status {found["status"]}, risk {found["risk"]}/100, '
                          f'{len(found["alerts"])} linked alerts, and {len(found["timeline"])} displayed evidence events. '
                          'Review the linked alert evidence and validate the source activity with the asset owner.')
                ref = [{"type": "incident", "id": found["id"]}] + [
                    {"type": "event", "id": item["id"]} for item in found["timeline"][:5]
                ] + [{"type": "alert", "id": item["id"]} for item in found["alerts"][:4]]
            elif data.intent in ("assets", "rules"):
                field = "affected" if data.intent == "assets" else "rules"
                counts = overview[field]
                answer = ("Top stored findings: " + ", ".join(f'{row["name"]} ({row["value"]})' for row in counts[:5]) + "."
                          if counts else "The selected period has no matching findings.")
                ref = []
            elif data.intent == "quality":
                quality = analytics.quality(conn, org)
                answer = (f'All-time ingestion submitted {quality["submitted"]} records: {quality["accepted"]} accepted, '
                          f'{quality["duplicates"]} duplicate, {quality["rejected"]} rejected, {quality["errors"]} failed, '
                          f'and {quality["pending"]} pending.')
                ref = []
            elif data.intent == "critical":
                answer = f'The selected time window contains {metrics["critical_alerts"]} critical alerts linked to visible events.'
                ref = [{"type": "alert", "id": item["id"]} for item in overview["recent_alerts"] if item["severity"] == "critical"]
            else:
                answer = (f'The selected period contains {metrics["events"]:,} stored events from {metrics["sources"]} sources. '
                          f'{metrics["threats"]:,} were flagged by rules or indicators, with {metrics["critical_alerts"]} critical alerts '
                          f'and {metrics["active_incidents"]} active investigations.')
            result = {"answer": answer, "evidence": ref, "method": "Evidence summary",
                      "uncertainty": "Findings are analyst review candidates. Scope is based on stored telemetry and the selected time window."}
        if metrics and data.intent in ("summary", "critical"):
            from .providers import interpretation
            commentary = interpretation(data.intent, metrics)
            if commentary:
                result["provider_commentary"] = commentary
        with db.engine.begin() as conn:
            key = db.insert(conn, db.ai_history, org=org, user=actor["user"], intent=data.intent, result=result, created=db.now())
        return {"id": key, **result}

    @router.get("/ai/history")
    def history(actor: Actor):
        h = db.ai_history.c
        with db.engine.connect() as conn:
            return db.records(conn, select(db.ai_history).where(h.org == actor["org"], h.user == actor["user"]).order_by(h.created.desc()).limit(25))

    @router.get("/reports")
    def reports(actor: Actor):
        r = db.reports.c
        with db.engine.connect() as conn:
            return db.records(conn, select(r.id, r.kind, r.format, r.created).where(r.org == actor["org"]).order_by(r.created.desc()).limit(100))

    @router.post("/reports", status_code=201)
    def make(data: Report, actor: Actor):
        security.rate(("report", actor["user"]), 20)
        org = actor["org"]
        with db.engine.begin() as conn:
            if data.kind == "incident":
                if not data.incident:
                    raise HTTPException(422, "Choose an incident")
                content = incident_detail(conn, org, data.incident)
                records = content["timeline"]
            elif data.kind == "quality":
                content = analytics.quality(conn, org)
                records = [content]
            elif data.kind == "assets":
                records = rows(conn, db.assets, org, limit=200)
                content = {"assets": records}
            elif data.kind == "models":
                from .ml import load
                model = load()
                content = model["metadata"] if model else {"status": "No trained model available"}
                records = [content.get("metrics", content)]
            else:
                content = analytics.overview(conn, org, data.hours)
                records = content["timeline"]
            document = {"title": f"ThreatLens AI · {data.kind.title()} Report", "generated": db.now(),
                        "hours": data.hours, "content": content, "records": records,
                        "methodology": "Computed from tenant-scoped stored telemetry. UTC event timestamps define analytics windows.",
                        "limitations": "Findings require verification. Synthetic and replayed telemetry may be included."}
            key = db.insert(conn, db.reports, org=org, kind=data.kind, format=data.format, created=document["generated"], data=document)
            db.log(conn, org, actor["email"], "report.created", key)
            db.insert(conn, db.notifications, org=org, title=f'{data.kind.title()} report generated', target=key,
                      created=db.now(), severity="informational")
            return {"id": key, "format": data.format, "created": document["generated"]}

    @router.get("/reports/{key}/download")
    def download(key: str, actor: Actor):
        with db.engine.connect() as conn:
            row = owned(conn, db.reports, actor["org"], key)
        document = row["data"]
        format = row["format"]
        name = "threatlens-" + row["kind"] + "-" + key[:8]
        if format == "csv":
            return csv_response(name, document["records"])
        if format == "json":
            return attachment(json.dumps(document, indent=2), name, format, "application/json")
        output = io.BytesIO()
        if format == "xlsx":
            from openpyxl import Workbook
            workbook = Workbook()
            meta = workbook.active
            meta.title = "Report"
            for field in ("title", "generated", "hours", "methodology", "limitations"):
                meta.append([field, safe_cell(document[field])])
            sheet = workbook.create_sheet("Records")
            records = document["records"]
            if records:
                keys = list(records[0])
                sheet.append(keys)
                for item in records:
                    sheet.append([safe_cell(item.get(k)) for k in keys])
            workbook.save(output)
            return attachment(output.getvalue(), name, format, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        from xml.sax.saxutils import escape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        styles = getSampleStyleSheet()
        flow = [Paragraph(escape(document["title"]), styles["Title"]),
                Paragraph(escape(document["generated"]), styles["Normal"]),
                Paragraph(escape(document["methodology"]), styles["Normal"]),
                Paragraph(escape(document["limitations"]), styles["Normal"]), Spacer(1, 14)]
        content = document["content"]
        summary = content.get("metrics", {k: v for k, v in content.items() if not isinstance(v, (list, dict))})
        for k, v in summary.items():
            flow.append(Paragraph(escape(f"{k.replace('_', ' ').title()} · {str(v)}"), styles["Normal"]))
        if document["records"]:
            flow.append(Paragraph("Evidence and observations", styles["Heading2"]))
            for item in document["records"][:30]:
                content = " · ".join(f"{k}: {v}" for k, v in item.items() if not isinstance(v, (list, dict)))
                flow.append(Paragraph(escape(content[:800]), styles["BodyText"]))
        SimpleDocTemplate(output, title=document["title"]).build(flow)
        return attachment(output.getvalue(), name, format, "application/pdf")
