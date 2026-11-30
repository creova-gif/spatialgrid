# SpatialGrid Brand Kit v1.0

Master design file (editable): **SpatialGrid — Brand Identity & Design System v1.0** in Paper
(`app.paper.design/file/01M8MVC2C0AXMPVGDSPV01ER5Z`). This directory is the shipped export bundle.

## Files
- `logo.svg` — "Lattice Route" master mark (ink + signal accent, transparent)
- `logo-mono.svg` — single-color variant (`currentColor`)
- `favicon.svg` — 64×64, ink plate + signal node
- `app-icon.svg` — 512×512 maskable-safe (mark inside 80% zone)
- `tokens.json` — three-layer tokens (primitive → semantic → component)
- `tokens.css` — CSS custom properties, `.sg-field` (light) and `.sg-instrument` (dark)

## Core rules
- Mark = a facility node routed through a lattice to a target. Construction on an 8-unit grid.
- Min size: 16px favicon uses `favicon.svg` only. Clear space = 1× node width on all sides.
- Never: stretch, recolor arbitrarily, place on busy imagery without scrim, pair with generic map pins.
- Type: Space Grotesk (display), Inter (body), JetBrains Mono (code/coordinates).

## Claims appendix (binding on all brand output)
- Distances are **straight-line (Haversine, WGS84)** — never market as road/driving distance.
- Dispatch is **heuristic CVRP** (OR-Tools GUIDED_LOCAL_SEARCH) — never "optimal" or "best route".
- No live traffic or road-network routing exists in v0.2.0 — do not imply it.
- Benchmarks must cite dataset + hardware + command; synthetic data is labeled.
- No partner/customer logos or quotes — none exist.
- Map attribution (`© OpenStreetMap contributors`, basemap provider) must stay visible.

## Accessibility
Contrast table and remediation are on board A15 of the Paper file. Summary: ink/bone 16.79:1 (AAA);
signal/ink 9.80:1; ochre/bone 4.86:1; ash and chrome are non-text colors only.
Gap/approximate/synthetic data use pattern encodings, not color alone.

## exports/
- `spatialgrid-brandbook.pdf` — 17-page combined brand guide (all artboards, A0–A16)
- `A0–A16 *.png` — per-board PNG exports from the Paper master
