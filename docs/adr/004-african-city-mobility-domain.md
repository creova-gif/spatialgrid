# ADR-004: African-City Mobility Domain Extension (Transit, Corridors, Siting)
- **Status:** Accepted
- **Owner:** Justin Mafie

## Context
The ICP expanded beyond generic facilities/logistics to traffic modeling, public
transport coordination, logistics, and infrastructure planning — Africa-first,
but applicable wherever informal transit dominates: paratransit (matatu, danfo,
trotro, boda in Africa; jeepneys, angkot, colectivos, minibuses elsewhere)
carries the majority of trips in many cities and formal transit data is sparse
or absent. Three questions
drove the design:

1. How do we model a hybrid formal + informal transit network in the same
   typed, deterministic contract layer as facilities?
2. Which new analysis tools deliver planning value (coverage, transfers,
   congestion, siting) without introducing non-determinism?
3. How does this advance the moat register (process power, proprietary
   resources) rather than just adding features?

## Decision
Extend the existing neuro-symbolic surface with five deterministic tools and a
second tenant-scoped index:

- **`TransitIndex`** (`src/spatialgrid/index/transit_index.py`) — per-`org_id`
  `STRtree` over transit stops, mirroring `SpatialIndex` conventions (RLock,
  strict tenant isolation, `TenantIsolationError`). Stops carry a
  `TransitCategory` (`formal` | `paratransit`) and optional `route_ids`.
- **`ingest_transit_network`** — bulk-load stops + routes (formal GTFS-style or
  informally-surveyed paratransit) into `TransitIndex` and `SQLiteFacilityStore`.
- **`transit_coverage`** — walking-distance coverage of demand nodes with an
  explicit formal-vs-paratransit split (the metric that matters when formal
  networks are thin: how much demand informal transit actually covers).
- **`interchange_analysis`** — quantifies formal↔paratransit transfer gaps:
  nearest cross-category stop distance per anchor stop, flagged against a
  walkable-transfer threshold.
- **`corridor_congestion`** (`src/spatialgrid/solver/traffic.py`) — classic BPR
  volume-delay function per corridor segment: v/c ratio, congested travel time,
  and Level of Service (A–F).
- **`optimize_siting`** (`src/spatialgrid/solver/siting.py`) — greedy
  maximal-covering location selection for new stops/depots against demand
  nodes, with a `(1 - 1/e)` submodular approximation guarantee.
- **`transit-demo` CLI** + `examples/nairobi_*` datasets + `examples/MANIFEST.yaml`
  provenance manifest (SHA-256 hashed) as the IP provenance register seed.
- Benchmark extended from 20 → 30 deterministic queries across 7 categories.

## Alternatives Considered
- **GTFS(-flex) as the canonical ingest format.** Rejected for now: paratransit
  networks in African cities rarely publish GTFS (DigitalMatatus-style data is a
  curated exception). A flat typed contract (stops + routes + category) ingests
  both formal and surveyed-informal data without a heavyweight spec dependency.
  A GTFS adapter (`load_transit_network_gtfs`, exposed as `--gtfs` on
  `serve`/`serve-http`/`transit-demo`) was added on top of the contract without
  changing the index — formal-category stops/routes are derived from
  `stops.txt`/`routes.txt`/`trips.txt`/`stop_times.txt` with `shapes.txt`
  geometry.
- **Microscopic / agent-based traffic simulation (SUMO, MATSim).** Rejected: it
  breaks determinism guarantees and exceeds what planning teams need at the
  screening stage. BPR is deterministic, auditable, and matches the repo's
  exact-geometry thesis.
- **Optimal (ILP) facility location.** Rejected: greedy max-covering is
  deterministic, fast, has a provable `(1 - 1/e)` bound, and needs no additional
  solver dependency. OR-Tools CP-SAT exact siting is a future option behind the
  same contract.
- **Extending `SpatialIndex` with a `kind` field.** Rejected: a separate
  `TransitIndex` keeps facility and transit lifecycles independent and avoids
  conflating two different entity contracts in one tree.

## Consequences & Failure Modes
- **Consequence:** MCP surface grows to 12 tools; HTTP gains five authenticated
  `/v1/*` endpoints; OpenAPI spec, CLI, and benchmark all extended in lockstep.
- **Consequence (moat):** the provenance-manifested Nairobi dataset +
  30-query reproducible benchmark advance `proprietary_resources` to M2 and
  `process_power` to M3 (see `docs/strategy/moat_register.yaml`).
- **Failure mode:** BPR with synthetic v/c inputs is a screening model, not a
  calibrated one — honest labeling in `MANIFEST.yaml` prevents overstating
  accuracy. Real calibration requires probe counts/GPS traces (M4 gate).
- **Failure mode:** straight-line (Haversine) walking distance underestimates
  real pedestrian impedance where street networks are discontinuous —
  documented limitation; network-routing is a documented follow-up.
- **Failure mode:** greedy siting output depends on deterministic tie-breaking;
  tie-break by `candidate_id` keeps results reproducible across runs/platforms.
