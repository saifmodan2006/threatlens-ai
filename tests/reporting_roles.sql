BEGIN;
CREATE ROLE tl_bi_validation NOLOGIN;
CREATE ROLE tl_bi_unmapped NOLOGIN;
GRANT USAGE ON SCHEMA threatlens_bi TO tl_bi_validation, tl_bi_unmapped;
GRANT SELECT ON threatlens_bi.fact_event, threatlens_bi.hourly_activity TO tl_bi_validation, tl_bi_unmapped;
INSERT INTO threatlens_bi.reader_workspaces(role_name, organization_id)
SELECT 'tl_bi_validation', org FROM security_events GROUP BY org ORDER BY count(*) DESC LIMIT 1;
SELECT org, count(*) AS mapped_expected FROM security_events
WHERE org IN (SELECT organization_id FROM threatlens_bi.reader_workspaces WHERE role_name='tl_bi_validation') GROUP BY org;
SET ROLE tl_bi_validation;
SELECT count(*) AS mapped_actual FROM threatlens_bi.fact_event;
SELECT count(*) AS hourly_rows FROM threatlens_bi.hourly_activity;
SELECT NOT has_table_privilege(current_user,'public.security_events','SELECT') AS operational_read_denied;
RESET ROLE;
SET ROLE tl_bi_unmapped;
SELECT count(*) AS unmapped_rows FROM threatlens_bi.fact_event;
ROLLBACK;
