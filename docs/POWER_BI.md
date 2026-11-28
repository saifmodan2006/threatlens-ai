# Power BI integration

Alembic creates tenant-scoped facts and dimensions in the `threatlens_bi` PostgreSQL schema. A reporting administrator provisions a distinct reporting login per workspace. An unmapped role sees zero rows. Grant read access solely to the views.

```sql
CREATE ROLE bi_example LOGIN;
INSERT INTO threatlens_bi.reader_workspaces(role_name, organization_id)
VALUES ('bi_example', '<workspace-id>');
GRANT CONNECT ON DATABASE threatlens TO bi_example;
GRANT USAGE ON SCHEMA threatlens_bi TO bi_example;
GRANT SELECT ON threatlens_bi.fact_event, threatlens_bi.fact_alert,
  threatlens_bi.fact_incident, threatlens_bi.fact_ingestion,
  threatlens_bi.dim_asset, threatlens_bi.dim_source, threatlens_bi.dim_rule,
  threatlens_bi.hourly_activity TO bi_example;
```

Provision passwords separately. Connect through the private network or approved Power BI gateway. Create `ServerName` and `DatabaseName` parameters and use the [Power Query example](../powerbi/source.pq). For offline analysis export scoped CSVs from Event Explorer or Reports. A [sample event fact export](../powerbi/sample-events.csv) contains 720 synthetic records from an actual demonstration workspace.

Use [DimDate](../powerbi/dim_date.dax) as the date dimension and link each fact's UTC date. Join source ID to events and ingestion, asset name to events and incidents, and rule ID to alerts. Add the [DAX measures](../powerbi/measures.dax) once the relationships are active.

Display pending records beside ingestion validity so an unfinished batch is visible. The reviewed alert false-positive share divides operator-marked false positives by reviewed closed alerts. The research model's test false-positive rate uses actual negative observations. Power BI Desktop is required to author and verify a PBIX file.

| Page | Suggested content |
|---|---|
| Executive security overview | Event and alert cards, hourly trend, active investigations |
| Threat analytics | Severity, category, historical comparisons |
| Incident management | Case status and mean time to resolve |
| Network traffic | Bytes and packets by protocol and source |
| Detection performance | Rule findings and reviewed false positives |
| Data quality | Accepted, rejected, duplicate and failed rows |
| Asset risk | Peak risk, active cases and event count by asset |

No PBIX file has been produced or validated.
