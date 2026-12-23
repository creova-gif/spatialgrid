# SpatialGrid: Large Spatial Reasoning & Physical-World Data Infrastructure — Research Agenda & IP Provenance

**Repository:** `spatialgrid`  
**Focus:** - **Model:** Venture Startup (Spatial API & SaaS Workspace $299+/mo)

## 1. Core Research Questions
1. **Deterministic Verification:** How do we guarantee verifiable, low-latency correctness and auditability where generic foundation models hallucinate or fail silently?
2. **Domain Adaptation & Efficiency:** What specialized algorithms, schemas, or compact models minimize cost per successful outcome while beating general-purpose baselines?
3. **Resilience & Privacy:** How do we deliver high reliability under intermittent connectivity, strict data-residency laws, and adversarial threat models?
4. **African-City Mobility (ADR-004, `docs/research/AFRICAN_MOBILITY_BRIEF.md`):**
   - What walking-impedance model is honest for paratransit coverage where pedestrian networks are unmapped (isochrones vs. Haversine + uncertainty bands)?
   - Can BPR corridor screening be calibrated to a usable error band from sparse probe counts?
   - What minimal schema captures surveyed (non-GTFS) paratransit networks while remaining emit-compatible with GTFS for interop?
   - How do formal↔informal transfer gaps best translate into siting priorities that planning teams act on?

## 2. Experimental Discipline
- Review prior art and established open standards before claiming novelty (never reinvent standard cryptography or protocols unnecessarily).
- Record every hypothesis, baseline, dataset version, and negative finding in `experiments/`.
- Clearly separate synthetic, laboratory, pilot, and production measurements.

## 3. IP & Data Rights Provenance
- Document all open-source dependencies and license obligations.
- Separate Apache-2.0 / OSS core logic from proprietary models, curated datasets, or commercial enterprise extensions.
- Never train on or reuse customer data without explicit lawful authorization.
