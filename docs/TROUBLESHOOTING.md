# Troubleshooting

| Symptom | Check |
|---|---|
| Missing Docker engine | Start Docker Desktop and rerun Compose once the engine is available. |
| Local gateway returns 502 | Run `docker compose ps -a` and `docker compose logs migrate api web gateway`. Check `/ready`. |
| Uploaded rows stay pending | Inspect `docker compose logs worker redis`. Confirm PostgreSQL and Redis are healthy. |
| Old events are missing | Select All activity. Charts use the original event timestamp. |
| No geographic locations | Configure a country database and ingest eligible public telemetry. Synthetic and private addresses stay excluded. |
| Model registry is empty | Train a model, restart API and worker, and submit compatible new telemetry. |
| Python native extensions are blocked on Windows | Run training, notebooks and API tests inside the Linux image. |
| Browser shows polling | Verify WebSocket proxying and origin configuration. |
