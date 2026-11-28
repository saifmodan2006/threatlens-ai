# API

OpenAPI is served at [local API documentation](http://127.0.0.1:8080/docs). Sign in using `POST /api/v1/auth/login` and retain the session cookie. The UI and the API use the same origin.

Submit `source`, `mode` and a `records` array to `POST /api/v1/events/batch`. HTTP 202 indicates submission. System Health shows stored, rejected, duplicate and failed counts. Uploads accept CSV, JSON and JSON Lines and support up to 1,000 rows and 5 MiB. The collector script batches larger files.

The event explorer uses `GET /api/v1/events` with allowlisted parameters for time, source, mode, severity, category, protocol, literal text search and sorting. Use `offset` and `limit` for pagination. CSV and JSON exports use the same filters and cap results at 10,000. WebSocket notifications at `/ws/events`, `/ws/alerts` and `/ws/system` carry change stamps. The REST API remains authoritative after reconnect.

Use `/health` for process liveness and `/ready` to check dependencies.
