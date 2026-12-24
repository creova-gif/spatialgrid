# Design-Partner Pilot Kit — SpatialGrid

Purpose: convert a design partner (county transport department, BRT planning
consultant, logistics operator, or a mapping consortium like DigitalMatatus)
into the workload validation that advances `process_power` to **M4
(Commercial)** and, if their data is exclusively licensed, deepens
`proprietary_resources` toward M4.

## What the partner gets

- Deterministic spatial reasoning over **their** network: no hallucinated
  coordinates, distances, or coverage figures — every number is computed,
  auditable, and seed-reproducible.
- Coverage honesty: real walking-network impedance (`impedance="network"`)
  instead of straight-line claims. On our Nairobi reference stack
  (DigitalMatatus feed + OSM streets), haversine overstates coverage by
  ~6 points (87.5% → 81.25%).
- Formal-vs-paratransit coverage split, interchange gap quantification,
  corridor congestion screening, and maximal-covering stop siting — over
  MCP tools or an authenticated HTTP API.
- Full data portability: their data stays exportable at all times. No lock-in.

## What we need from the partner

1. **Authorized data** (see `docs/data/PARTNER_DATA_SPEC.md`): transit
   network (GTFS or our JSON contract), demand nodes, optionally a walking
   graph — plus a signed data-rights grant stating scope of use.
2. **One real planning question** they already answer manually (e.g. "what
   share of Ward X is within 600m walk of service?").
3. **2–4 hours/week for 4–6 weeks**: one integration call, one midpoint
   review, one results review.
4. **Workload validation**: agreement to compare SpatialGrid outputs against
   their existing method on the same question.

## Pilot protocol (maps to the M4 acceptance criteria)

| Phase | Week | Activity | Evidence produced |
| --- | --- | --- | --- |
| Intake | 0 | Data-rights grant signed; datasets ingested; MANIFEST-registered | Provenance record, ingest diagnostics |
| Integration | 1–2 | `--gtfs`/`--transit-network`/`--walk-graph` load; coverage + interchange baseline | Reproducible baseline report |
| Validation | 3–4 | Same question answered by SpatialGrid vs partner's existing method | Side-by-side accuracy/latency table |
| Review | 5–6 | Results review; decision on paid tier | Signed pilot report; M4 evidence |

## Success criteria (honest bar for M4)

- Deterministic outputs reproduce identically across runs (seed-fixed).
- Coverage/impedance figures agree with partner ground truth within an
  agreed tolerance, OR divergences trace to data quality (documented).
- Partner confirms willingness to reference the pilot outcome (case study
  or paid conversion).

## Known limitations to state up front

- Public Nairobi fixtures are survey-era (DigitalMatatus 2019, OSM 2026-07);
  partner data will be fresher — that's the point.
- `corridor_congestion` is screening-grade BPR, not calibrated simulation.
- Demand magnitudes in the bundled fixtures are synthetic; partners supply
  real demand (census aggregates, ridership, survey counts).

## Outreach targets (highest fit first)

1. **DigitalMatatus consortium** — already produces the canonical Nairobi
   paratransit feed; natural pilot for GTFS-driven coverage work.
2. **NAMATA / county transport departments** — BRT corridor planning is the
   exact `corridor_congestion` + `optimize_siting` use case.
3. **BRT/transit planning consultancies** — reuse across many client cities.
4. **Trufi Association / AddisMapTransit** — informal-network mapping orgs
   in other African cities (Addis, Accra, Dar es Salaam).
