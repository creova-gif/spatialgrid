# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `examples/nairobi_digitalmatatus_gtfs_2019.zip` — the **real** DigitalMatatus Nairobi GTFS feed (4,284 stops / 136 routes, 2019 survey) as an unmodified upstream artifact, CC0-licensed per the Kenya Open Data catalog, SHA-256 registered in `examples/MANIFEST.yaml` with full provenance + license notes.
- `--gtfs-category formal|paratransit` flag on `transit-demo` + `category` parameter on `load_transit_network_gtfs` — informal-network feeds (e.g. DigitalMatatus) can now ingest as `paratransit` so the formal/informal coverage split stays meaningful.

### Fixed
- `transit-demo` stride-samples stop-derived siting candidates to stay under the `optimize_siting` 2,000-candidate cap — validated end-to-end against the real DigitalMatatus Nairobi feed (4,284 stops / 136 routes, zero skipped rows).

## [0.3.0] - 2026-12-23

### Added
- Network-distance walking impedance (ADR-005): `ingest_walk_graph` tool (13th MCP tool) + `POST /v1/transit/walk-graph/ingest`, `WalkGraphIndex`/`WalkGraphView` per-org walking-network store with STRtree snapping, multi-source tagged Dijkstra (`solver.walking.network_distances`), and `impedance: "haversine" | "network"` + `snap_max_km` on `transit_coverage` and `optimize_siting`. On the Nairobi example, network impedance reveals the haversine mode overstates coverage by ~25 points (93.75% → 68.75% at 600m).
- `examples/nairobi_walk_graph.json` synthetic metro-grid walk graph (2385 nodes / 4672 edges, MANIFEST-registered) and `--walk-graph` flag on `serve`/`serve-http`/`transit-demo`; `transit-demo` reports haversine and network coverage/siting side-by-side.
- GTFS adapter (`load_transit_network_gtfs` in `spatialgrid.index`): parses a GTFS feed (directory or `.zip` — `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`, optional `shapes.txt` for geometry) into `ingest_transit_network` payloads, mapping GTFS `route_type` to modes and selecting each route's longest `stop_times` sequence deterministically. Exposed via `--gtfs` on `serve`/`serve-http`/`transit-demo` (combinable with `--transit-network`), with skipped-row diagnostics in the demo output.
- African-city mobility domain extension (ADR-004): five new deterministic tools — `ingest_transit_network` (formal + paratransit stops/routes), `transit_coverage` (demand coverage with formal-vs-paratransit split), `interchange_analysis` (formal↔paratransit transfer gaps), `corridor_congestion` (BPR volume-delay model, v/c ratios, LOS A–F), and `optimize_siting` (greedy maximal-covering stop/depot siting) — exposed over MCP (12 tools total), authenticated `/v1/*` HTTP endpoints, and OpenAPI `3.1.0` schemas.
- `TransitIndex` (`spatialgrid.index.transit_index`) — per-`org_id` `STRtree` over transit stops with `TenantIsolationError` scoping, plus `TransitCategory` (`formal`/`paratransit`) contract types in `models.py`.
- Nairobi example datasets (`examples/nairobi_transit_network.json`, `nairobi_demand.geojson`, `nairobi_corridors.json`) with `examples/MANIFEST.yaml` SHA-256 IP provenance register, `spatialgrid transit-demo` CLI command, and `--transit-network` flag on `serve`/`serve-http`.
- `docs/research/AFRICAN_MOBILITY_BRIEF.md` domain research brief and `docs/adr/004-african-city-mobility-domain.md`.
- 23 transit/mobility unit tests (`tests/test_transit.py`).

### Changed
- Benchmark suite extended from 20 to 30 deterministic queries across 7 categories (adds `transit_coverage`, `interchange_analysis`, `corridor_congestion`, `optimize_siting` cases vs naive baselines).

- OpenAPI `3.1.0` specification endpoint (`GET /openapi.json`) generated from Pydantic v2 models (`spatialgrid.api.openapi`).
- WCAG 2.1 AA accessibility landmarks (`aria-label`, `aria-live="polite"`, `:focus-visible`), KPI summary bar, and Deck.gl map click-to-query in `/workspace`.
- Security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/v1/*`).
- Bounded OR-Tools solver concurrency (`max_concurrent_solves=4` via `threading.Semaphore`, safe across event loops and serving threads).
- Enterprise governance & operations documentation: [`.github/CODEOWNERS`](.github/CODEOWNERS), [`.env.example`](.env.example), [`docs/adr/002-storage-and-api-gateway.md`](docs/adr/002-storage-and-api-gateway.md), and [`docs/RUNBOOK.md`](docs/RUNBOOK.md).

### Security
- Rate-limiter hardening for per-`org_id` sliding-window enforcement (`_SlidingWindowRateLimiter`, rejecting non-positive `limit_rpm` and returning HTTP `429` on `/v1/*` saturation).

## [0.2.0] - 2026-11-26

### Added
- Non-blocking `anyio.to_thread.run_sync` execution for CPU/IO-bound HTTP endpoints (`/v1/facilities/ingest`, `/v1/facilities/nearest`, `/v1/coverage-gap`, `/v1/dispatch/optimize`) so OR-Tools solves never block the asyncio event loop.
- Thread-safe Prometheus metrics registry (`spatialgrid.api.metrics.MetricsRegistry`) exposed at `GET /metrics` (`text/plain; version=0.0.4`).
- `h3_grid_disk` and `SpatialIndex.facilities_in_h3_ring` for fast H3 neighborhood queries.
- Request DoS/memory bounds on `CoverageGapRequest.demand_nodes` (`max_length=10000`), `OptimizeDispatchRequest.stops` (`max_length=500`), and `OptimizeDispatchRequest.vehicles` (`max_length=100`).

## [0.1.0] - 2026-11-26

### Added
- Neuro-symbolic spatial indexing package (`spatialgrid.index`) backed by Shapely `STRtree` and Uber H3 with strict `org_id` tenant isolation, `RLock` thread safety, `remove_facility`/`list_facilities`, and atomic JSON snapshot persistence (`save_snapshot`/`load_snapshot`).
- Deterministic OR-Tools CVRP solver (`spatialgrid.solver`) with vehicle capacity, `max_distance_km`, time-window (`time_window_start_min`/`time_window_end_min`), `max_duration_min`, `service_time_min` constraints, GeoJSON export (`routes_to_geojson`), duplicate `demand_id` validation, post-solve route validation, and baseline heuristics.
- MCP server (`spatialgrid.mcp_tools`) exposing `healthcheck`, `ingest_geojson`, `list_facilities`, `remove_facility`, `nearest_facilities`, `coverage_gap`, and `optimize_dispatch` with structured logging.
- Durable SQLite WAL facility store (`spatialgrid.storage.SQLiteFacilityStore`) with `(org_id, facility_id)` composite primary key and `--db-path` CLI integration.
- Authenticated Starlette/Uvicorn HTTP API gateway (`spatialgrid.api.create_http_app`, `spatialgrid serve-http`) with Bearer token `org_id` binding, `GET /` redirect to `/workspace`, `/readyz`, `GET /v1/h3/summary`, per-org sliding-window rate limiting, `2 MiB` payload guard, `X-Request-ID` correlation, `?format=geojson` dispatch export, and JSON error mapping.
- Interactive Deck.gl + MapLibre dispatch workspace at `GET /workspace` with upgraded interactive controls, `docker-compose.yml`, and `examples/chicago_facilities.geojson`.
- Multi-stage `Dockerfile`, `.dockerignore`, `SECURITY.md`, PEP 561 `src/spatialgrid/py.typed` marker, and `gitleaks` secret-scanning job in CI.
- CLI (`spatialgrid.cli`) supporting `serve`, `serve-http`, `demo`, and `benchmark`.
- 20-query deterministic benchmark suite (`spatialgrid.benchmarks`) and 60 unit/integration tests (`ruff`, `mypy --strict`, `pytest`).
- GitHub templates, CI workflow, MIT `LICENSE`, `CONTRIBUTING.md`, and `docs/adr/001-neuro-symbolic-architecture.md`.
