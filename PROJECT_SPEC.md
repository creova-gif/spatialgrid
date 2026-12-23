# SpatialGrid: Large Spatial Reasoning & Physical-World Data Infrastructure

- **Model:** Open-Core — Venture Startup (Spatial API & SaaS Workspace $299+/mo)
- **Open-Core Boundary:** MIT-licensed deterministic core — `index/`, `solver/`, `mcp_tools/`, `benchmarks/`, CLI/HTTP surfaces, example fixtures. Commercial layer = hosted multi-tenant workspace, authorized proprietary datasets, and enterprise extensions (per `docs/strategy/moat_register.yaml`).
- **Thesis Alignment:** #21/#64 Large Spatial Models, #22 Physical-World Data Infra, #24 Smart Logistics
- **Full Google Doc Spec:** [SpatialGrid: Large Spatial Reasoning & Physical-World Data Infrastructure](https://docs.google.com/document/d/1md2MK0mGl94w_zDAy70Wyk3TkijTFsXOtcqGvnLTNbE/edit?usp=drivesdk&ouid=110227624285917376281)
- **Portfolio Strategy:** [00 - Startup & Open-Source Cross-Project Strategy](https://docs.google.com/document/d/12Wpg5mMGnjnl2uhMBTOR0QqRzQj8kwfzTLpvLoRuB5Q/edit?usp=drivesdk&ouid=110227624285917376281)

## 1. Goal & Problem
Fuse floorplans, GIS/satellite layers, transit networks (formal + paratransit), and routing constraints into an H3/R-tree + OR-Tools neuro-symbolic engine so agents reason accurately about physical space.

## 2. Target Customer (ICP) & Monetization
Logistics/fleet dispatch teams, warehouse automation teams, municipal/utility operations planners — expanded (ADR-004) to mobility & transit planning, **Africa-first but worldwide**: county/municipal transport departments, BRT/corridor planning consultants, and paratransit/informal-transit formalization programs in African cities, plus the same informal-transit markets globally (jeepneys, angkot, colectivos, minibuses across Latin America and South/Southeast Asia) (see `docs/research/AFRICAN_MOBILITY_BRIEF.md`).

## 3. Tech Stack
Python (shapely, geopandas, ortools) or Rust (geo, rstar, h3o), PostGIS/DuckDB Spatial, Deck.gl, MCP tools.

## 4. Evaluation & Acceptance Thresholds
100% geometrically valid routes/capacities; under 2% optimality gap vs. exact OR-Tools; p95 spatial query < 100ms. Extended (ADR-004): transit coverage/interchange/congestion/siting outputs must be deterministic and seed-reproducible; BPR corridor outputs honestly labeled as screening-grade until calibrated against probe data.

## 5. Key Architectural Decisions
- **ADR-001:** Neuro-symbolic architecture: LLM translates intent into typed solver queries; exact geometry/OR-Tools computes coordinates.
- **ADR-004:** African-city mobility domain: dedicated `TransitIndex` (formal + paratransit), BPR corridor congestion, greedy max-covering siting — five new deterministic tools, 30-query benchmark, provenance-manifested example datasets.
- **ADR-005:** Network-distance walking impedance: `ingest_walk_graph` + `impedance`/`snap_max_km` contract on `transit_coverage` and `optimize_siting`, flat JSON graph contract over an OSMnx dependency.

## 6. Day 1–5 Quickstart
- [x] Set up index/, solver/, mcp_tools/, and benchmarks/ directories
- [x] Load OpenStreetMap/GeoJSON facility data into shapely/h3 with exact distance + capacity filters
- [x] Expose 3 deterministic spatial tools (nearest_facilities, coverage_gap, optimize_dispatch)
- [x] Run 20-query benchmark proving 100% geometric accuracy vs. raw LLM guessing

## 7. Mobility Extension (ADR-004, shipped 2026-12-22)
- [x] `TransitIndex` with per-org tenant isolation for formal + paratransit stops/routes
- [x] Five new tools: `ingest_transit_network`, `transit_coverage`, `interchange_analysis`, `corridor_congestion`, `optimize_siting` (12 total over MCP + HTTP + CLI)
- [x] Nairobi example dataset with SHA-256 provenance manifest (`examples/MANIFEST.yaml`)
- [x] Benchmark extended to 30 queries across 7 categories
- [ ] Acquire authorized real paratransit dataset (DigitalMatatus-derived or partner survey) — proprietary_resources M3 gate
- [ ] First design-partner pilot — process_power M4 gate
