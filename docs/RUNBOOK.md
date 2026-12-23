# SpatialGrid Operational Runbook

## 1. Startup & Probes

### Starting the HTTP Gateway
Use `.env.example` as a reference for environment variables (`SPATIALGRID_API_KEYS`, `SPATIALGRID_DB_PATH`, `SPATIALGRID_HOST`, `SPATIALGRID_PORT`, `SPATIALGRID_RATE_LIMIT_RPM`).

```bash
PYTHONPATH=src .venv/bin/python -m spatialgrid.cli serve-http \
  --host "${SPATIALGRID_HOST:-127.0.0.1}" \
  --port "${SPATIALGRID_PORT:-8080}" \
  --db-path "${SPATIALGRID_DB_PATH:-.spatialgrid.db}" \
  --require-auth \
  --rate-limit-rpm "${SPATIALGRID_RATE_LIMIT_RPM:-120}"
```

Or via Docker Compose:

```bash
docker compose up -d --build
```

### Health, Readiness & Metrics Endpoints

| Endpoint | Purpose | Expected Healthy Response |
| --- | --- | --- |
| `GET /healthz` | Liveness probe | `200 OK` `{"status":"ok","service":"spatialgrid"}` |
| `GET /readyz` | Readiness probe (index + storage initialized) | `200 OK` `{"status":"ready","orgs_indexed":<int>}` |
| `GET /metrics` | Prometheus text exposition (`0.0.4`) | `200 OK` with `spatialgrid_*` metrics |

---

## 2. Prometheus Alert Conditions

Monitor the following metrics exposed at `GET /metrics`:
- `spatialgrid_http_requests_total{method,path,status}`
- `spatialgrid_http_request_duration_ms_sum{path}` / `spatialgrid_http_request_duration_ms_count{path}`
- `spatialgrid_orgs_indexed`
- `spatialgrid_facilities_indexed_total`

### Recommended Alert Rules

1. **High `5xx` Error Rate**
   - **Condition:** `rate(spatialgrid_http_requests_total{status=~"5.."}[5m]) / rate(spatialgrid_http_requests_total[5m]) > 0.01`
   - **Action:** Check gateway logs by `X-Request-ID`, verify SQLite disk space/permissions, and inspect recent deployments.
2. **Elevated Solver Latency (`/v1/dispatch/optimize`)**
   - **Condition:** `(rate(spatialgrid_http_request_duration_ms_sum{path="/v1/dispatch/optimize"}[5m]) / rate(spatialgrid_http_request_duration_ms_count{path="/v1/dispatch/optimize"}[5m])) > 2000`
   - **Action:** Check if the solve semaphore (`max_concurrent_solves=4`) is saturated by concurrent CVRP requests; verify `time_limit_seconds` and stop counts (`<= 500` stops, `<= 100` vehicles).
3. **Sustained `429` Rate Limiting**
   - **Condition:** `rate(spatialgrid_http_requests_total{status="429"}[5m]) > 0.5`
   - **Action:** Identify noisy tenant or misconfigured client retry loop; adjust `--rate-limit-rpm` if traffic growth is legitimate.

---

## 3. Backup & Recovery

### Online SQLite WAL Backup
SQLite runs in `WAL` mode (`PRAGMA journal_mode=WAL;`). Never copy the `.db` file alone while the process is writing; use `sqlite3 .backup` for a consistent online snapshot:

```bash
sqlite3 "${SPATIALGRID_DB_PATH:-.spatialgrid.db}" ".backup '/var/backups/spatialgrid-$(date -u +%Y%m%dT%H%M%SZ).db'"
```

To restore from a backup:
1. Stop the `spatialgrid` service.
2. Replace the active database file (and remove stale `-wal` / `-shm` sidecar files if restoring from a clean `.backup` file).
3. Restart `serve-http` and verify `GET /readyz` and `spatialgrid_facilities_indexed_total` on `GET /metrics`.

### Atomic JSON Snapshot Recovery
For MCP/CLI deployments using `--state-file` or manual `SpatialIndex.save_snapshot` / `load_snapshot`:
- `save_snapshot` writes atomically via a temporary file rename.
- To recover, point `spatialgrid serve --state-file <snapshot.json>` at the last known-good snapshot, or re-ingest canonical GeoJSON via `POST /v1/facilities/ingest`.

---

## 4. Incident Triage & Rollback

### Incident Triage (`X-Request-ID` Correlation)
Every HTTP response includes an `X-Request-ID` header (echoed from the caller or generated as a UUID).
1. Capture the failing `X-Request-ID` from the client or reverse proxy.
2. Filter `spatialgrid.api` logs for that `X-Request-ID` to trace auth, rate-limit (`429`), payload (`413`), validation (`422`), or unhandled errors (`500`).
3. Confirm probe status with `curl -fsS http://127.0.0.1:8080/healthz` and `/readyz`.

### Rollback Procedure
- **Git / Source Deployment:**
  ```bash
  git checkout v0.2.0
  docker compose up -d --build
  ```
- **Container Image Deployment:**
  Pin `image: spatialgrid:0.2.0` (or the previous known-good immutable tag/digest) in `docker-compose.yml` or your orchestrator manifest, then redeploy and verify `/healthz` and `/readyz`.
