# ADR-002: Durable Storage & HTTP API Gateway Architecture
- **Status:** Accepted
- **Owner:** Justin Mafie

## Context
[ADR-001](001-neuro-symbolic-architecture.md) established SpatialGrid's in-memory neuro-symbolic kernel (`SpatialIndex` + OR-Tools CVRP solver) over MCP and CLI. Production deployments additionally require:
1. Durable facility persistence across process restarts without introducing external database operations overhead for single-node or edge deployments.
2. An HTTP/REST gateway (`serve-http`) with multi-tenant authentication, bounded request/solver concurrency, and operational observability.
3. Non-blocking request handling so CPU-bound OR-Tools `GUIDED_LOCAL_SEARCH` solves do not stall asyncio health probes or fast spatial queries.

## Decision
1. **SQLite WAL Persistence (`spatialgrid.storage.SQLiteFacilityStore`):**
   - Persist facilities in SQLite configured with `PRAGMA journal_mode=WAL;` and `PRAGMA synchronous=NORMAL;` under a thread-safe `threading.RLock`.
   - Enforce tenant isolation at the schema level using a composite primary key `PRIMARY KEY (org_id, facility_id)` with an index `idx_facilities_org` on `(org_id)` and Pydantic v2 validation (`Facility.model_validate_json`) on load.
   - Retain atomic JSON snapshot persistence (`SpatialIndex.save_snapshot` / `load_snapshot`) for lightweight portability and recovery.
2. **Starlette + Uvicorn HTTP Gateway (`spatialgrid.api.app`):**
   - Serve `/v1/*` endpoints, `/workspace`, `/openapi.json`, `/healthz`, `/readyz`, and `/metrics` via Starlette and Uvicorn.
   - Enforce a `2 MiB` (`DEFAULT_MAX_BODY_BYTES`) request payload cap, `X-Request-ID` correlation, and security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on `/v1/*`).
   - Protect `/v1/*` endpoints with an in-memory per-`org_id` sliding-window rate limiter (`_SlidingWindowRateLimiter`, HTTP `429` on limit exceeded).
3. **Non-Blocking Execution & Bounded Solver Concurrency:**
   - Offload CPU- and I/O-bound spatial/storage operations from the asyncio event loop using `anyio.to_thread.run_sync`.
   - Gate concurrent OR-Tools CVRP solves with a `threading.Semaphore(max_concurrent_solves=4)` acquired inside the `to_thread` worker so `/healthz`, `/readyz`, `/metrics`, and fast `STRtree` queries remain responsive under load. (A semaphore is used instead of `anyio.CapacityLimiter` because the latter binds to the first event loop that touches it and is unsafe when the app is served by more than one loop — e.g. starlette `TestClient`'s per-request portals, which deadlocked `test_concurrent_api_requests_stress`.)
4. **Constant-Time Bearer Authentication:**
   - Load `SPATIALGRID_API_KEYS` (JSON mapping `token -> org_id`) and validate `Authorization: Bearer <token>` headers using `hmac.compare_digest` to prevent timing side-channels, binding the authenticated `org_id` to every `/v1/*` request (`_check_org_match`).
5. **Prometheus Observability (`spatialgrid.api.metrics.MetricsRegistry`):**
   - Expose Prometheus text exposition (`text/plain; version=0.0.4`) at `GET /metrics` with `spatialgrid_http_requests_total`, `spatialgrid_http_request_duration_ms_sum`, `spatialgrid_http_request_duration_ms_count`, `spatialgrid_orgs_indexed`, and `spatialgrid_facilities_indexed_total`.

## Alternatives Considered
1. **PostgreSQL + PostGIS as a Mandatory Dependency:** Rejected for the default gateway because requiring an external database complicates local development, CI, and single-container deployments; `SQLiteFacilityStore` keeps zero-dependency startup while preserving clean repository interfaces for a future Postgres adapter.
2. **Multiprocessing / Celery Worker Queue:** Rejected for the initial HTTP gateway because `anyio.to_thread.run_sync` with a bounded semaphore avoids serialization overhead for in-memory `STRtree` state and keeps deployment to a single container image.
3. **API Key Lookup via Python `dict` Equality Only:** Rejected in favor of iterating candidate keys with `hmac.compare_digest` to avoid timing leaks on token verification.

## Consequences & Failure Modes
- **Positive Consequences:**
  - Single-process, zero-external-dependency deployment with durable WAL persistence and sub-100ms spatial queries.
  - Event loop remains unblocked during 1s+ OR-Tools solves, keeping liveness/readiness probes reliable.
  - Built-in Prometheus metrics and `X-Request-ID` tracing without sidecar agents.
- **Failure Modes & Mitigations:**
  - *Single-node state & rate limits:* In-memory `SpatialIndex` and `_SlidingWindowRateLimiter` are local to one process; horizontal scaling requires sticky routing or an external shared store/rate-limiter.
  - *Solver queue saturation:* High concurrent `/v1/dispatch/optimize` traffic queues behind `Semaphore(4)` (waiters hold `to_thread` worker slots). Mitigated by tuning `max_concurrent_solves`, enforcing `--rate-limit-rpm`, and alerting on elevated `spatialgrid_http_request_duration_ms_sum` / count ratios.
  - *WAL file growth:* Long-running write workloads can grow `-wal` files if not checkpointed. Mitigated via `sqlite3 .backup` procedures documented in `docs/RUNBOOK.md`.
