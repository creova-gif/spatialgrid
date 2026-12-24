# Partner Data Specification — SpatialGrid

What a design partner must supply for a pilot to run, and the data-rights
terms required. Contracts are deliberately format-agnostic: GTFS, GeoJSON,
or our flat JSON schemas all land in the same per-`org_id` indexes.

## 1. Ingest contracts

| Dataset | Format | Entry point | Required fields |
| --- | --- | --- | --- |
| Transit network | GTFS dir/`.zip` **or** `ingest_transit_network` JSON | `--gtfs`, `--transit-network`, `POST /v1/transit/ingest` | stops (`stop_id`, `location`, `category`, `modes`), routes (`route_id`, `category`, `mode`, `stop_ids`) |
| Walking graph | Walk-graph JSON (`nodes`/`edges`) | `--walk-graph`, `ingest_walk_graph`, `POST /v1/transit/walk-graph/ingest` | nodes (`node_id`, `location`), edges (`edge_id`, `u`, `v`, `length_km`?) |
| Demand | GeoJSON FeatureCollection **or** inline `demand_nodes` | `--demand-geojson`, request field | `location`, `demand_units`, `demand_id` |
| Corridor segments | `corridor_congestion` JSON | `--corridors`, request field | `segment_id`, `path`, `lanes`, `capacity_vph`, `demand_vph`, `free_flow_kmh` |

Every entity carries `org_id` — all indexes are tenant-isolated and
`TenantIsolationError` is raised on cross-org payloads.

## 2. Data-rights requirements (non-negotiable)

- **Explicit grant in writing** covering: scope (pilot use, benchmark
  evaluation, derived aggregate metrics), duration, and whether the data may
  appear in `examples/` (registered in `MANIFEST.yaml` with SHA-256).
- **Provenance metadata at handoff**: collection method, survey dates,
  spatial coverage, known gaps. This lands verbatim in the MANIFEST entry —
  the register never relabels.
- **No PII**: demand and trace data must be aggregated/anonymized before
  handoff (ward/zone-level counts, not individual trips).
- **Portability**: partner retains export of everything ingested; deletion
  on request. No model training on partner data without separate opt-in.

## 3. Exclusivity tiers

| Tier | License shape | Moat effect |
| --- | --- | --- |
| Open reference | CC0/ODbL public feeds (DigitalMatatus, OSM) | Baseline fixtures; non-exclusive |
| Licensed pilot data | Partner grants pilot-scope use, may publish aggregates | Advances proprietary_resources M3→M4 if held-out validation passes |
| Exclusive partner data | Partner grants exclusive commercial use in the mobility domain | The durable moat asset — cannot be scraped or re-collected cheaply |

## 4. Paratransit survey guidance (if the partner collects fresh data)

Minimum viable field survey for a matatu-style network:

1. **Ride-along GPS traces** per route (one device per direction), tagged
   with route identity — becomes `routes[].geometry` + stop sequence.
2. **Stop inventory**: location + name/signboard + shelter flag — becomes
   `stops[]` with `category="paratransit"`.
3. **Operational attributes** (optional but valuable): headways, fare,
   fleet size — lands in `metadata`, honest-labeled.
4. Export as GTFS (`stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt`,
   `shapes.txt`) — then `--gtfs --gtfs-category paratransit` ingests
   directly with zero conversion code.

## 5. Registration flow

On ingest of partner data into `examples/`:

1. Drop the file into `examples/` (raw, unmodified upstream artifact).
2. Compute `sha256`, add a MANIFEST entry with `provenance` block:
   `source_url`/`producer`, `retrieved`, `license`, `suitable_for`,
   `NOT_suitable_for`.
3. Mark `attributes_basis` as REAL only when every row traces to the
   licensed source; otherwise SYNTHETIC.
4. Update `docs/strategy/moat_register.yaml` evidence when the dataset
   changes a gate claim.
