# Domain Research Brief — African-City Mobility (Transit, Traffic, Logistics, Infrastructure Planning)

**Status:** Research (informs `docs/strategy/moat_register.yaml` proprietary-resources + process-power gates)
**Date:** 2026-12-22
**Scope:** Traffic modeling, public transport coordination, logistics, and infrastructure planning — **Africa-first, worldwide**: the beachhead is African cities, but the same informal/paratransit-dominated transit structure exists globally (jeepneys in the Philippines, angkot/minibuses in Indonesia, colectivos/peseros in Latin America, shared minibuses across South Asia). The tools are region-agnostic; the go-to-market wedge is African.

---

## 1. Why This Domain Fits SpatialGrid

African urban mobility is structurally different from the markets most spatial
software is built for:

- **Paratransit dominance.** Informal/shared transit — matatu (Kenya), danfo
  (Lagos), trotro (Accra), dala-dala (Dar es Salaam), boda-boda/okada/moto
  two-wheelers — carries the majority of motorized trips in most Sub-Saharan
  cities. Formal fixed-route systems are thin or absent.
- **Severe data sparsity.** Transit agencies often lack GTFS feeds; where feeds
  exist (e.g. DigitalMatatus for Nairobi, Trufi/AddisMap for Addis Ababa), they
  were produced by volunteer/academic mapping campaigns, not by operators.
- **Rapid urbanization.** UN projections put the fastest urban growth globally
  in Sub-Saharan Africa through 2050 — planning demand is compounding while
  tooling remains thin.
- **Infrastructure decisions are spatially irreversible.** BRT corridors,
  terminals, and depot siting are multi-decade commitments; a deterministic,
  auditable screening layer has real buyer value for donors, county transport
  departments, and logistics operators.

SpatialGrid's thesis — *exact geometry and solvers behind typed tool contracts
so agents never hallucinate space* — is a direct fit: planners need auditable
coverage/congestion numbers, not LLM-plausible prose.

## 2. Data Landscape

| Source | Coverage | License/Access | Fit |
| --- | --- | --- | --- |
| **OpenStreetMap** | Best-available street + POI coverage in most African cities; paratransit routes/stops inconsistent | ODbL | Base geometry, demand proxies, corridor paths |
| **DigitalMatatus (Nairobi)** | Semi-formal matatu routes + stops, GTFS-converted, 2018–2019 survey vintage | **CC0 1.0** (Kenya Open Data / openAFRICA catalog declaration; GitLab mirror has no LICENSE file) | Strongest existing paratransit reference dataset — now ingested (`examples/nairobi_digitalmatatus_gtfs_2019.zip`, 4,284 stops / 136 routes) |
| **Trufi Association / AddisMapTransit** | Crowdsourced GTFS for Addis Ababa and partner cities (Cochabamba, etc.) | Open tools; data licensing varies | Model for how informal networks get formalized |
| **GTFS / GTFS-RT feeds** | Formal systems: Cape Town MyCiTi, Johannesburg Rea Vaya, BRT systems | Operator-dependent | `ingest_transit_network` formal-category path |
| **Probe/GPS traces** (WhereIsMyTransport historical archive, operator telematics) | Scarce post-2023; private | Commercial/partnership | Congestion calibration — needed to move corridor work beyond screening |
| **World Bank SSATP, UN-Habitat, ITDP, WRI Ross Center** | Policy reports, city diagnostics, BRT planning guides | Public | Demand assumptions, KPI thresholds, credibility |
| **National census / DHS / land-use grids** (WorldPop, GRID3) | Gridded population surfaces | Open/CC-BY | Demand-node generation for `transit_coverage` |

**Honest gaps:** real-time positions are rare (few agencies run AVL); pedestrian
networks are under-mapped (our Haversine coverage is a documented screening
approximation, not walk-time truth); congestion ground truth requires probe
counts we do not yet hold.

## 3. Competitive Landscape

| Player | What they do | Gap SpatialGrid exploits |
| --- | --- | --- |
| **Optibus** | Enterprise transit scheduling/planning SaaS (formal agencies) | Formal-only mental model; heavy enterprise sales motion; no paratransit modeling, no agent-native tool surface |
| **Via / Remix** | Planning + on-demand transit, US/EU-centric | Assumes agency-run formal networks; weak on informal-sector supply |
| **WhereIsMyTransport** | Paratransit data collection + GTFS production in emerging markets | **Defunct (wound down 2023)** — proves demand for the data layer, but nobody productized the *analysis* layer on top |
| **Trufi Association** | OSS apps + crowdsourced mapping tools | Mapping-first; not a deterministic spatial reasoning engine or solver surface |
| **PTV Visum / Aimsun / SUMO** | Micro/meso traffic simulation | Expert desktop tooling, expensive + slow to stand up; not agent-consumable; overkill for screening |
| **Esri / generic GIS** | Spatial analysis platform | Generalist; no transit-category semantics, no deterministic solver contracts for LLM agents |
| **Bespoke consultancy (ITDP, WRI, local firms)** | Corridor + BRT planning studies | Human-speed, non-reproducible; exactly what an auditable screening engine displaces at the front of engagements |

**Positioning:** SpatialGrid is the *deterministic reasoning layer* between raw
mapped data (OSM/GTFS/surveys) and planning decisions — agent-consumable,
auditable, tenant-isolated, and honest about screening vs. calibration. The
defunct WhereIsMyTransport left a data vacuum; nobody owns the analysis layer
on top of paratransit data. Because the model is *formal + informal categories
on generic stop/route geometry*, it ports to any informal-transit market
worldwide — Africa is the wedge, not the ceiling.

## 4. Moat Positioning (maps to `moat_register.yaml`)

- **Proprietary resources (M3 reached 2026-12-23):** the DigitalMatatus GTFS
  feed is now a MANIFEST-registered artifact (CC0, SHA-256, unmodified
  upstream zip) validated end-to-end through `--gtfs` ingest. Because CC0 is
  openly licensed, the defensibility rests on curation + pipeline, not
  exclusivity — deepening toward M4 needs an *exclusive* authorized dataset
  (partner survey, GPS traces, operational telemetry). Every partner survey
  we ingest (with explicit rights) compounds an asset no scraping competitor
  can legally rebuild.
- **Process power (M3 → M4 path):** the 30-query seed-deterministic benchmark
  is the reproducible-harness evidence. M4 requires a paying design partner
  (county transport department, BRT planning consultant, or logistics operator)
  validating on real workloads.
- **Counter-positioning:** open-core + agent-native (MCP) + honest benchmark
  reporting is a posture incumbents (per-seat enterprise GIS/scheduling) cannot
  copy without cannibalizing their sales motion.
- **Brand trust:** `MANIFEST.yaml` SHA-256 provenance + explicit
  synthetic-vs-real labeling in every dataset is the procurement-grade honesty
  story — donors and multilateral buyers (World Bank SSATP programs) weight
  auditability heavily.

## 5. ICP Refinement

Primary (beachhead): **municipal/county transport departments and BRT/corridor
planning consultants** in Nairobi, Dar es Salaam, Accra, Lagos, Addis Ababa,
Dakar. Secondary: **logistics/fleet operators** (existing `optimize_dispatch`
ICP) and **donor/multilateral program teams** (World Bank SSATP, AFD, GIZ)
funding urban-mobility diagnostics. Expansion (worldwide): informal-transit
markets in Southeast Asia (Manila jeepneys, Jakarta/Indonesian angkot), Latin
America (colectivos, peseros, combis), and South Asia (shared minibuses) — same
formal+informal structure, same data-sparsity problem, no code change required.

Wedge use-case: *paratransit coverage + interchange gap audits* — quantifying
where informal transit already serves demand and where formal investment
(BRT, terminals, formalization) actually adds coverage. This is a report
consultants currently hand-produce in weeks; SpatialGrid produces it
deterministically in seconds.

## 6. Open Research Questions (feeds RESEARCH_AGENDA.md)

1. What walking-impedance model is honest enough for paratransit coverage
   where pedestrian networks are unmapped — isochrone approximations vs.
   Haversine with uncertainty bands?
2. Can corridor congestion screening (BPR) be calibrated to within a usable
   error band from sparse probe counts alone?
3. What is the minimal schema extension needed for surveyed (non-GTFS)
   paratransit stop/sequence capture — and can GTFS-approxs be emitted back
   out for interop?
4. Which Kenyan / Tanzanian / Ghanaian procurement channels accept open-core
   tooling with provenance manifests — and what certification do they need?

## 7. Sources & Caveats

- Built from public-domain knowledge of the African urban mobility literature
  (SSATP, ITDP, UN-Habitat, academic paratransit mapping literature) — **not**
  from live primary research this cycle.
- WhereIsMyTransport's 2023 wind-down is well-documented. DigitalMatatus
  GTFS licensing resolved: **CC0** per the Kenya Open Data catalog entry —
  verified and recorded in `examples/MANIFEST.yaml` (2026-12-23); other
  artifacts (maps, shapefiles) still need per-artifact verification before
  redistribution.
- All quantitative claims about "majority of trips" are directional (literature
  consensus: paratransit carries 50–90%+ of motorized trips in major
  Sub-Saharan cities depending on city and definition).
