# ADR-005: Walking-Network Impedance via Ingested Graphs (Dijkstra)
- **Status:** Accepted
- **Owner:** Justin Mafie

## Context
`transit_coverage` measured walking access as straight-line (haversine)
distance to the nearest stop. Haversine systematically *overestimates*
coverage: real walking follows the street network, where detours typically
run 1.25–1.6× the Euclidean distance, and barriers (highways, rivers,
estates) can make a "nearby" stop unreachable. On the Nairobi example
dataset, haversine reports 93.75% demand coverage at a 600m walk radius;
network distance reports 68.75% — a 25-point honesty gap that is exactly
the class of overclaim this engine exists to eliminate.

## Decision
- **`WalkGraphIndex`** (`spatialgrid.index.walk_graph`) — per-`org_id`
  store of walking-network graphs (`WalkGraphNode` + `WalkGraphEdge`
  models), with an STRtree-backed `snap()` (point → nearest graph node
  within `snap_max_km`) exposed via an immutable `WalkGraphView`.
- **Multi-source tagged Dijkstra** (`solver.walking.network_distances`):
  stops snap to graph nodes (snap leg counts toward the walk budget) and
  fan out with cutoff = `walk_distance_km`; each node records
  `(distance, source_tag)` so callers recover the *nearest stop in network
  terms*, not just reachability. Demand nodes snap similarly (leg added at
  compare time).
- `transit_coverage` and `optimize_siting` gain
  `impedance: "haversine" | "network"` + `snap_max_km`; both responses
  echo `impedance` so consumers can tell which model produced the figure.
  In siting, each candidate's coverage set is one Dijkstra fan-out from
  its snapped location — O(candidates × E log V). `ingest_walk_graph` is the 13th MCP
  tool; `POST /v1/transit/walk-graph/ingest` is the HTTP path; `--walk-graph`
  loads a `{nodes, edges}` JSON file on `serve`/`serve-http`/`transit-demo`.
- Graph format is a plain JSON contract (nodes with `GeoPoint`s, edges
  with explicit or haversine-derived `length_km`, `bidirectional` flag) —
  produced offline from OSM via OSMnx/osmium, not by this package.

## Alternatives Considered
- **OSMnx/osmium dependency for live `.osm.pbf` parsing.** Rejected for
  now: it drags geopandas/GDAL-class native deps into the deterministic
  core and couples ingest to a heavyweight pipeline. A flat JSON contract
  keeps the engine self-contained; producers can export from whatever
  stack they prefer. Revisit if the adapter path becomes the bottleneck.
- **Contraction hierarchies / precomputed routing (OSRM, Valhalla).**
  Rejected: external services break the standalone-determinism guarantee
  and add operational surface. Multi-source Dijkstra over metro-scale
  graphs (~5k edges) answers a coverage query in ~1ms — no need yet;
  revisit at national scale.
- **Per-call graph embedding inside transit requests.** Rejected:
  re-serializing the graph per query is wasteful and muddles tenancy;
  a per-org index mirrors how `TransitIndex` already works.

## Consequences & Failure Modes
- Positive: coverage figures become honest where a graph exists; the
  haversine fallback stays for orgs without one — degradation is explicit,
  not silent (`impedance` is in the response).
- Failure mode: **partial graph coverage** reads as low transit coverage.
  Nodes/stops beyond `snap_max_km` of any graph node are unreachable —
  on a CBD-only graph, suburban demand scores 0. Mitigation: snap failures
  are deterministic and reportable; callers must match graph extent to the
  analysis extent.
- Failure mode: synthetic/mistagged graphs silently skew results —
  mitigated by the MANIFEST provenance register (synthetic labeling is
  mandatory).
- Walk graphs are **not yet persisted** to SQLite (in-memory only, loaded
  via `--walk-graph` or `ingest_walk_graph`); persistence can follow the
  transit-store pattern when needed.
