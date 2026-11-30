# ADR-003: Brand identity & design system — "Lattice Route" direction
- **Status:** Accepted
- **Owner:** Justin Mafie

## Context
SpatialGrid ships without a designed identity. Marketing, docs, the `/workspace` UI
(Deck.gl + MapLibre) and future commercial surfaces need one coherent system that
(a) reads as spatial/operational rather than generic-SaaS, (b) survives at favicon
size, (c) encodes the project's truth-in-claims constraints — Haversine distances
are approximations, heuristic dispatch is not provably optimal, synthetic demo data
must be distinguishable from real data.

## Decision
Adopt the "Lattice Route" identity and the field-kit/survey-instrument design system
documented in Paper file `01M8MVC2C0AXMPVGDSPV01ER5Z` and exported under `brand/`:
- Mark: facility node (square) routed through a lattice to a target ring, 8-unit grid.
- Palette: ink/bone/paper + signal-yellow accent; verdigris=covered, flag-red=gap,
  blueprint=index/synthetic.
- Type: Space Grotesk / Inter / JetBrains Mono.
- Two map themes (Field light, Instrument dark) with a fixed element vocabulary and
  permanent attribution chrome.
- Three-layer tokens (`brand/tokens.json`, `brand/tokens.css`) as single source.
- Data-provenance encodings (solid/dashed/dotted/hatch) are binding: approximate
  (Haversine) = dashed ochre, synthetic = dotted blueprint, unavailable = gray hatch.
- A claims register (board A15 / `brand/README.md`) governs all marketing language.

## Alternatives Considered
- Hex-first mark (H3-native): rejected — derivative of Uber H3's own identity.
- Globe/pin marks: rejected — generic, and pins imply point markers the product doesn't use.
- Road-snapped route styling: rejected — would misrepresent straight-line distances.

## Consequences & Failure Modes
- `brand/` assets are the only canonical exports; PNG/PDF variants derive from SVG masters.
- Marketing copy must pass the claims register; violations are a brand-bug, not copy taste.
- Risk: signal yellow fails as text on bone (measured) — mitigated: ochre carries text,
  signal reserved for fills/accents; contrast table published with remediation.
- No source code modified by this decision.
