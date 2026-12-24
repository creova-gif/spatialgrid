# spatialgrid — Execution Checklist

## Wave 1: Day 1–5 Setup
- [x] Set up `index/`, `solver/`, `mcp_tools/`, and `benchmarks/` directories
- [x] Load OpenStreetMap/GeoJSON facility data into Shapely `STRtree` + H3 with exact distance + capacity filters
- [x] Expose 3 deterministic spatial tools (`nearest_facilities`, `coverage_gap`, `optimize_dispatch`) via MCP & CLI
- [x] Run 20-query benchmark proving 100% geometric accuracy vs. raw LLM guessing

## Wave 2: MVP & Eval Gate
- [x] Write ADR-001 in `docs/adr/`
- [x] Implement core pipeline + deterministic unit/eval tests
- [x] Verify CI workflow passes (`ruff`, `mypy --strict`, `pytest`, `spatialgrid benchmark`)

## Wave 3: Launch & Design Partner Validation
- [x] Publish clean `README.md` with reproducible benchmark numbers
- [x] Run first external design-partner or open-source release (v0.3.0 published 2026-12-23)

## Wave 4: Mobility Domain — Africa-first, worldwide (ADR-004)
- [x] `TransitIndex` (`index/transit_index.py`) — per-org STRtree over formal + paratransit stops with tenant isolation
- [x] `ingest_transit_network` tool + SQLite persistence for stops/routes
- [x] `transit_coverage` — demand-vs-stop coverage with formal/paratransit split
- [x] `interchange_analysis` — formal↔paratransit transfer-gap quantification
- [x] `corridor_congestion` — BPR volume-delay model, v/c ratios, LOS A–F (`solver/traffic.py`)
- [x] `optimize_siting` — greedy maximal-covering siting for new stops/depots (`solver/siting.py`)
- [x] Nairobi example datasets + `examples/MANIFEST.yaml` IP provenance register (SHA-256)
- [x] `spatialgrid transit-demo` CLI + `--transit-network` flag on `serve`/`serve-http`
- [x] Benchmark extended 20 → 30 queries (7 categories), test suite +23 transit tests
- [x] ADR-004, `docs/research/AFRICAN_MOBILITY_BRIEF.md`, moat register gate updates
- [x] Authorized real paratransit dataset acquisition (DigitalMatatus GTFS, CC0, MANIFEST-registered) → proprietary_resources `M3`
- [ ] Design-partner pilot with real workload data → process_power `M4`
- [x] GTFS adapter on top of `ingest_transit_network` (`load_transit_network_gtfs`, dir/.zip + `--gtfs` flag)
- [x] Network-distance (non-Haversine) walking impedance for coverage tools (ADR-005: `ingest_walk_graph` + `impedance="network"` on `transit_coverage` and `optimize_siting`)
