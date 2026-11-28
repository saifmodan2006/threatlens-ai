# Architecture

```mermaid
flowchart LR
  A[Authorized CSV JSON and Suricata events] --> V[FastAPI validation]
  R[Historical and synthetic replay] --> V
  V --> O[(PostgreSQL outbox)]
  O --> S[(Redis Streams)]
  S --> W[Consumer group worker]
  W --> D[Rules indicators and batch ML]
  D --> P[(PostgreSQL evidence and workflow state)]
  P --> F[REST analytics and WebSocket notifications]
  F --> N[Next.js workspace]
  P --> B[Power BI reporting views]
  P --> I[Read-only evidence summaries and report snapshots]
```

The API creates the job and normalized outbox payload in one transaction. The worker publishes pending batches to Redis, which uses synchronous AOF flushing in Compose. A crash between publish and outbox deletion can cause redelivery. A tenant lock, stable event fingerprints and a job completion guard prevent duplicate durable outcomes. New outbox entries are checked at 50 ms intervals when the worker is idle. Redis sends and acknowledgements are grouped. PostgreSQL keeps source creation and admission serialized separately from rule evaluation and case mutation. Ingestion uses bulk writes and one account- and replay-scoped lookup for count-rule evidence per batch. Workers reclaim idle pending messages. They acknowledge only after a durable write or after recording a final processing error and dead-letter pointer.

The PostgreSQL all-time dashboard reads daily event and anomaly counters by workspace, source and severity. Statement triggers maintain these counters in the same transaction as base-table changes. PostgreSQL maintains alert visibility, severity, category, rule and flagged-event group counts in the same transactions as their source records. Unfiltered all-time reads use these groups and indexed workflow lookups in one repeatable-read snapshot. Source and severity filters resolve visibility from the underlying evidence links.

WebSockets carry change notifications. The browser fetches current pages over REST and polls while disconnected. Replay stores a cursor and control state in PostgreSQL. The cursor measures queued records. System Health shows durable outcomes. Run one replay service and one API replica with the bundled local configuration.
