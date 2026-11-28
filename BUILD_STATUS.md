# ThreatLens AI build status

| Phase | Implemented work and current verification |
|---|---|
| 1. Foundation | Monorepo, Compose, PostgreSQL, Redis, Alembic, Argon2id sessions, tenant roles and theme. The local stack is running. |
| 2. Analytics | Synthetic generator, uploads, validated field mapping, SQL analytics, quality scoring and nine reproducible notebooks. All notebooks executed inside Docker. Publisher datasets have not been imported. |
| 3. Streaming | Transactional outbox, Redis group, replay controls, worker retries, duplicate-safe writes and WebSocket notifications. Verified that jobs staged while Redis was down drained after restart without duplicate events. Verified stored evidence and continued session access after PostgreSQL restart. |
| 4. Detection | Four starter rules, configurable thresholds, evidence, asset risk, exact indicator matching, and incident workflows. Alert, note, split and merge workflows passed API checks. Live PostgreSQL writes and case evidence were verified. |
| 5. Models | Actual evaluation of four supervised candidates and Isolation Forest on synthetic labeled flows. Artifacts stored in the Docker model volume. |
| 6. Interface | Responsive security workspace with 18 destinations. Browser tests passed for all 18 destinations, mobile navigation, synthetic replay, alert acknowledgement, investigation summaries and PDF download. |
| 7. AI and reporting | Deterministic summaries, optional external commentary adapters, PDF/CSV/Excel/JSON and Power BI integration files. Report exports and reporting-role scoping verified. External APIs and Power BI Desktop remain unverified. |
| 8. Quality and deployment | Production frontend build, local Compose startup, six API tests, two PostgreSQL regression tests, three browser tests, nine notebooks and JavaScript dependency audit passed. The optimized paced run reached 111.10 events/s at p95 0.472 s. The million-record run reached 1,377.03 events/s at p95 1.201 s. The all-time dashboard rerun at one million records achieved p95 1.5173 s and maximum 1.5778 s across 20 requests, including the planner fix for smaller workspaces. Eight concurrent dashboard clients completed 1,846 reads at p95 0.1141 s while the same million-record workspace committed 100 events/s. The 32-client synchronized test completed 2,688 reads at p95 0.8429 s and committed 6,000 events in 60 seconds. GitHub Actions YAML parsed locally. A hosted CI run and cloud deployment are pending. |

## Stack choices

The project uses Next.js, React Query, Tailwind, custom CSS components, Lucide and ECharts. It uses SQLAlchemy Core with PostgreSQL in Compose and SQLite for isolated API tests. It consolidates backend services into one image with separate worker and replay entry points. Scikit-learn, XGBoost, NumPy, pandas, Polars and other research libraries are pinned. The UI uses native accessible forms and tables in place of a full shadcn/ui, React Hook Form, Zod, Zustand and TanStack Table implementation.

## Open from the full brief

Open work includes public-corpus ingestion and evaluation, SHAP and production model drift monitoring, configurable retention, notification delivery preferences, external email and webhooks, password-reset delivery, scheduled and richer reports, advanced query operators, more statistical chart types, the separate Vitest/RTL suite, full frontend and Python lint gates, and hosted production verification. GeoIP results require a licensed database. Power BI Desktop has no validated PBIX. The full load and failure matrix remains open beyond the verified million-record workload and recovery checks.
