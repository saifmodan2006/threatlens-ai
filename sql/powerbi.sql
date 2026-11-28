CREATE SCHEMA threatlens_bi;

CREATE TABLE threatlens_bi.reader_workspaces (
  role_name name PRIMARY KEY,
  organization_id varchar(64) NOT NULL REFERENCES public.organizations(id)
);

CREATE VIEW threatlens_bi.fact_event AS
SELECT e.id AS event_id, e.source AS source_id, CAST(e.timestamp AS timestamptz) AS occurred_utc,
       (CAST(e.timestamp AS timestamptz) AT TIME ZONE 'UTC')::date AS occurred_date,
       e.asset AS asset_name, e.category, e.protocol, e.mode, e.severity, e.risk, e.bytes, e.packets
FROM public.security_events e
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = e.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.fact_alert AS
SELECT a.id AS alert_id, a.rule AS rule_id, a.version AS rule_version, a.category, a.severity, a.status,
       a.risk, CAST(a.created AS timestamptz) AS detected_utc,
       (CAST(a.created AS timestamptz) AT TIME ZONE 'UTC')::date AS detected_date,
       EXTRACT(EPOCH FROM CAST(a.acknowledged AS timestamptz) - CAST(a.created AS timestamptz)) AS ack_seconds
FROM public.alerts a
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = a.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.fact_incident AS
SELECT i.id AS incident_id, i.asset AS asset_name, i.category, i.severity, i.status, i.risk,
       CAST(i.created AS timestamptz) AS created_utc, (CAST(i.created AS timestamptz) AT TIME ZONE 'UTC')::date AS created_date,
       EXTRACT(EPOCH FROM CAST(i.resolved AS timestamptz) - CAST(i.created AS timestamptz)) AS resolve_seconds
FROM public.incidents i
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = i.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.fact_ingestion AS
SELECT j.id AS job_id, j.source AS source_id, CAST(j.created AS timestamptz) AS submitted_utc,
       (CAST(j.created AS timestamptz) AT TIME ZONE 'UTC')::date AS submitted_date,
       j.submitted, j.rejected, j.accepted, j.duplicates, j.errors
FROM public.ingestion_jobs j
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = j.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.dim_source AS
SELECT s.id AS source_id, s.name AS source_name, s.mode
FROM public.data_sources s
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = s.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.dim_asset AS
SELECT a.name AS asset_name, a.kind, a.importance, a.status
FROM public.monitored_assets a
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = a.org AND r.role_name = current_user;

CREATE VIEW threatlens_bi.dim_rule AS
SELECT d.id AS rule_id, d.name AS rule_name, d.version AS current_version, d.enabled, d.category
FROM public.detection_rules d
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = d.org AND r.role_name = current_user
UNION ALL
SELECT DISTINCT a.rule, 'Trusted indicator', NULL::integer, NULL::boolean, NULL::varchar
FROM public.alerts a
JOIN threatlens_bi.reader_workspaces r ON r.organization_id = a.org AND r.role_name = current_user
WHERE NOT EXISTS (SELECT 1 FROM public.detection_rules d WHERE d.org = a.org AND d.id = a.rule);

CREATE VIEW threatlens_bi.hourly_activity AS
WITH hourly AS (
  SELECT DATE_TRUNC('hour', occurred_utc AT TIME ZONE 'UTC') AS hour_utc,
         COUNT(*) AS events, COUNT(*) FILTER (WHERE risk > 0) AS flagged, SUM(COALESCE(bytes, 0)) AS total_bytes
  FROM threatlens_bi.fact_event
  GROUP BY 1
)
SELECT *, AVG(events) OVER (ORDER BY hour_utc RANGE BETWEEN '5 hours'::interval PRECEDING AND CURRENT ROW) AS mean_observed_hour_events
FROM hourly;

REVOKE ALL ON SCHEMA threatlens_bi FROM PUBLIC
