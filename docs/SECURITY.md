# Application security

Passwords use Argon2id. Random session tokens are stored as hashes, set in HttpOnly SameSite cookies, and expire after 12 hours. Production requires secure cookies, explicit HTTPS origins and demo mode disabled. Browser mutation requests enforce origin and fetch-site checks. WebSockets validate the origin and session on connect and during updates.

Workspace queries require authentication and tenant scoping. Administrators manage workspace members, rules, indicators and audit access. Analysts ingest and investigate. Viewers read workspace records and may generate reports or evidence summaries. SQLAlchemy binds filters. Uploads and result sizes are capped. CSV and Excel cells neutralize formula prefixes. Arbitrary payloads and credential fields are discarded. Normalized asset, account and IP fields can still contain operational identifiers.

Analyst queries use fixed read-only intents. Optional model commentary requires explicit consent through environment settings and sends only numeric aggregates plus an allowlisted topic. Evidence and source text stay local.

The bundled gateway binds loopback. PostgreSQL and Redis are internal. API rate limits are process-local. Production rollout still requires operational privacy, retention, abuse monitoring, resource controls, backup and restore plans.
