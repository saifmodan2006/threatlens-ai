# ThreatLens AI build status

| Phase | Implemented work and current verification |
|---|---|
| 1. Foundation | Monorepo, Compose, PostgreSQL, Redis, Alembic, Argon2id sessions, tenant roles and theme. The local stack is running. |
| 2. Analytics | Synthetic telemetry and the checksummed UNSW-NB15 research files run through separate paths. All nine notebooks ran in research mode. The case study documents provenance, SQL analysis, quality and decision tradeoffs. |
| 3. Streaming | Transactional outbox, Redis group, replay controls, worker retries, duplicate-safe writes and WebSocket notifications. Verified that jobs staged while Redis was down drained after restart without duplicate events. Verified stored evidence and continued session access after PostgreSQL restart. |
| 4. Detection | Four starter rules, configurable thresholds, evidence, asset risk, exact indicator matching, and incident workflows. Alert, note, split and merge workflows passed API checks. Live PostgreSQL writes and case evidence were verified. |
| 5. Models | The original synthetic live model remains available. UNSW-NB15 research compares five supervised candidates and benign-only Isolation Forest. Expanded XGBoost scored 0.9348 holdout F1 and 0.8924 novel-vector F1. Versioned research artifacts include numerical distribution baselines and TreeSHAP evaluation. |
| 6. Interface | Responsive security workspace with 18 destinations. Browser tests passed for all 18 destinations, mobile navigation, synthetic replay, alert acknowledgement, investigation summaries and PDF download. |
| 7. AI and reporting | Deterministic summaries, optional external commentary, scheduled daily or weekly snapshots, PDF/CSV/Excel/JSON and Power BI integration files. Report exports and reporting-role scoping were verified. External APIs and Power BI Desktop remain unverified. |
| 8. Quality and deployment | Hosted build, API and browser tests, frontend unit tests, lint, dependency audits and secret scanning passed on [the portfolio run](https://github.com/saifmodan2006/threatlens-ai/actions/runs/46155902157). The portfolio million-record rerun matched the prior dashboard payload digest and measured 0.1066 s single-client p95. With 32 clients and 100 events/s ingestion, dashboard and ingestion p95 were 0.9161 s and 1.6304 s. See [the CI history](https://github.com/saifmodan2006/threatlens-ai/actions/workflows/ci.yml?query=branch%3Amain) and [benchmark results](docs/PERFORMANCE.md#portfolio-upgrade-verification). |

## Stack choices

The project uses Next.js, React Query, Tailwind, custom CSS components, Lucide and ECharts. It uses SQLAlchemy Core with PostgreSQL in Compose and SQLite for isolated API tests. It consolidates backend services into one image with separate worker and replay entry points. Scikit-learn, XGBoost, NumPy, pandas, Polars and other research libraries are pinned. The UI uses native accessible forms and tables in place of a full shadcn/ui, React Hook Form, Zod, Zustand and TanStack Table implementation.

## Open from the full brief

Advanced event filters, notification preferences, optional SMTP and one-tenant signed webhooks, password-reset delivery, scheduled reports and retention of unlinked telemetry are implemented. Public Compose configuration isolates synthetic data on a private backend network and caps resources. Its use on the internet requires an approved host, DNS and a deployment smoke test.

The PostgreSQL recovery rehearsal restored migration `0007` and 28,402 event rows into a separate database. A local HTTPS rehearsal verified the redirect, secure session, 720 synthetic events, linked evidence, PDF download, blocked ingestion and private database ports. A MaxMind test fixture verified the read-only database mount and address exclusions.

The production GeoIP database, live SMTP and webhook providers, external AI credentials with consent, and Power BI Desktop were unavailable for end-to-end validation. There is no validated PBIX or public demo URL. The research drift monitor accepts operator-supplied observations, and ML Laboratory can compare stored flows to the current runtime model reference. The wider load and failure matrix remains open.
