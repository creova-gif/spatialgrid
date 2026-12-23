"""Interactive Deck.gl workspace HTML page for SpatialGrid."""

from __future__ import annotations

WORKSPACE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SpatialGrid — Neuro-Symbolic Dispatch Workspace</title>
  <script src="https://unpkg.com/deck.gl@9.0.16/dist.min.js"></script>
  <script src="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js"></script>
  <link href="https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" rel="stylesheet" />
  <style>
    :root {
      --bg: #0b1120;
      --panel: #111827;
      --border: #1f2937;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #10b981;
      --warn: #f59e0b;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      display: grid;
      grid-template-columns: 380px 1fr;
      height: 100vh;
      overflow: hidden;
    }
    aside {
      background: var(--panel);
      border-right: 1px solid var(--border);
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      overflow-y: auto;
    }
    h1 { font-size: 18px; font-weight: 700; letter-spacing: -0.01em; }
    .subtitle { font-size: 12px; color: var(--muted); line-height: 1.4; }
    .section {
      border-top: 1px solid var(--border);
      padding-top: 10px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .row-3 { display: grid; grid-template-columns: 1fr 1fr 72px; gap: 8px; }
    label { display: block; font-size: 11px; color: var(--muted); margin-bottom: 3px; }
    input, textarea, button {
      width: 100%;
      min-height: 38px;
      padding: 7px 9px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #0f172a;
      color: var(--text);
      font-size: 12px;
    }
    input:focus-visible, textarea:focus-visible, button:focus-visible {
      outline: 2px solid #38bdf8;
      outline-offset: 2px;
    }
    textarea { font-family: ui-monospace, monospace; min-height: 68px; resize: vertical; }
    button {
      background: var(--accent);
      color: #052e16;
      font-weight: 600;
      border: none;
      cursor: pointer;
      margin-top: 2px;
    }
    button:hover:not(:disabled) { opacity: 0.92; }
    button:disabled { opacity: 0.55; cursor: wait; }
    .secondary { background: #1e293b; color: var(--text); border: 1px solid var(--border); }
    .kpi-bar {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      margin-bottom: 4px;
    }
    .kpi-card {
      background: #0f172a;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 7px 9px;
    }
    .kpi-label { font-size: 10px; color: var(--muted); text-transform: uppercase; }
    .kpi-value { font-size: 14px; font-weight: 700; color: var(--text); margin-top: 2px; }
    pre {
      background: #020617;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 10px;
      font-size: 11px;
      color: #cbd5e1;
      overflow-x: auto;
      max-height: 220px;
    }
    pre[data-state="error"] { border-color: #ef4444; color: #fecaca; }
    pre[data-state="ok"] { border-color: #10b981; }
    #map { width: 100%; height: 100%; position: relative; }
    @media (max-width: 820px) {
      body { grid-template-columns: 1fr; grid-template-rows: auto 1fr; }
      aside { max-height: 48vh; border-right: none; border-bottom: 1px solid var(--border); }
    }
  </style>
</head>
<body>
  <aside aria-label="Dispatch controls">
    <div>
      <h1>SpatialGrid Workspace</h1>
      <p class="subtitle">H3 + STRtree spatial index &amp; OR-Tools CVRP solver</p>
    </div>
    <div class="row">
      <div>
        <label for="orgId">Organization ID</label>
        <input id="orgId" value="demo-org" />
      </div>
      <div>
        <label for="apiToken">Bearer Token</label>
        <input id="apiToken" type="password" placeholder="Optional" />
      </div>
    </div>
    <button id="loadBtn" type="button">Load Facilities</button>
    <div class="section">
      <div class="row-3">
        <div>
          <label for="nearLat">Lat</label>
          <input id="nearLat" type="number" step="0.0001" value="41.8781" />
        </div>
        <div>
          <label for="nearLon">Lon</label>
          <input id="nearLon" type="number" step="0.0001" value="-87.6298" />
        </div>
        <div>
          <label for="nearLimit">Limit</label>
          <input id="nearLimit" type="number" min="1" max="50" value="3" />
        </div>
      </div>
      <button id="nearestBtn" type="button" class="secondary">Nearest Facilities</button>
    </div>
    <div class="section">
      <div>
        <label for="radiusKm">Service Radius (km)</label>
        <input id="radiusKm" type="number" step="0.5" min="0.5" value="10" />
      </div>
      <button id="gapBtn" type="button" class="secondary">Run Coverage Gap</button>
    </div>
    <div class="section">
      <button id="solveBtn" type="button" class="secondary">Run Sample Dispatch (GeoJSON)</button>
      <button id="h3Btn" type="button" class="secondary">H3 Summary</button>
    </div>
    <div class="section">
      <label for="ingestInput">GeoJSON FeatureCollection</label>
      <textarea
        id="ingestInput"
        placeholder='{"type":"FeatureCollection","features":[]}'
      ></textarea>
      <button id="ingestBtn" type="button" class="secondary">Ingest GeoJSON</button>
    </div>
    <div class="section">
      <div id="kpiBar" class="kpi-bar" aria-live="polite">
        <div class="kpi-card">
          <div class="kpi-label">Facilities</div>
          <div id="kpiFacilities" class="kpi-value">--</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Coverage</div>
          <div id="kpiCoverage" class="kpi-value">--</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Total Distance</div>
          <div id="kpiDistance" class="kpi-value">--</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Latency</div>
          <div id="kpiLatency" class="kpi-value">--</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">H3 Cells</div>
          <div id="kpiH3Cells" class="kpi-value">--</div>
        </div>
      </div>
      <label for="output">Status &amp; Metrics</label>
      <pre id="output" aria-live="polite">Ready. Click "Load Facilities" or click map.</pre>
    </div>
  </aside>
  <main id="map" role="application" aria-label="Interactive spatial map"></main>
  <script>
    const outputEl = document.getElementById("output");
    const orgInput = document.getElementById("orgId");
    const tokenInput = document.getElementById("apiToken");
    const styleUrl = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json";

    function getOrgId() {
      return orgInput.value.trim() || "demo-org";
    }

    function authHeaders() {
      const headers = { "Content-Type": "application/json" };
      const tok = tokenInput.value.trim();
      if (tok) headers["Authorization"] = "Bearer " + tok;
      return headers;
    }

    function sampleDemands(orgId) {
      return [
        {
          demand_id: "d-near",
          org_id: orgId,
          location: { lat: 41.885, lon: -87.635 },
          demand_units: 12
        },
        {
          demand_id: "d-west",
          org_id: orgId,
          location: { lat: 41.89, lon: -87.72 },
          demand_units: 14
        },
        {
          demand_id: "d-far",
          org_id: orgId,
          location: { lat: 42.12, lon: -87.98 },
          demand_units: 18
        }
      ];
    }

    let deckgl = null;
    if (window.deck && window.deck.DeckGL) {
      deckgl = new window.deck.DeckGL({
        container: "map",
        mapStyle: styleUrl,
        initialViewState: { longitude: -87.6298, latitude: 41.8781, zoom: 10.5 },
        controller: true,
        layers: [],
        onClick: (info) => {
          if (info && info.coordinate && info.coordinate.length >= 2) {
            const [lon, lat] = info.coordinate;
            document.getElementById("nearLat").value = lat.toFixed(5);
            document.getElementById("nearLon").value = lon.toFixed(5);
            outputEl.textContent =
              "Selected map point: " + lat.toFixed(5) + ", " + lon.toFixed(5);
          }
        }
      });
    }

    function setBusy(btn, busy) {
      if (!btn) return;
      if (busy) {
        if (!btn.dataset.label) btn.dataset.label = btn.textContent;
        btn.disabled = true;
        btn.textContent = "Loading...";
      } else {
        btn.disabled = false;
        if (btn.dataset.label) btn.textContent = btn.dataset.label;
      }
    }

    function setOutput(text, state) {
      outputEl.textContent = text;
      if (state) {
        outputEl.setAttribute("data-state", state);
      } else {
        outputEl.removeAttribute("data-state");
      }
    }

    function setKpis(opts) {
      const k = opts || {};
      if (k.facilities !== undefined) {
        document.getElementById("kpiFacilities").textContent = String(k.facilities);
      }
      if (k.coverage !== undefined) {
        document.getElementById("kpiCoverage").textContent = k.coverage;
      }
      if (k.distance !== undefined) {
        document.getElementById("kpiDistance").textContent = k.distance;
      }
      if (k.latencyMs !== undefined) {
        document.getElementById("kpiLatency").textContent = Math.round(k.latencyMs) + " ms";
      }
      if (k.h3Cells !== undefined) {
        document.getElementById("kpiH3Cells").textContent = String(k.h3Cells);
      }
    }

    function renderLayers(opts) {
      if (!deckgl || !window.deck) return;
      const { facilities, routeGeojson, uncoveredNodes, nearestMatches } = opts || {};
      const layers = [];
      if (facilities && facilities.length) {
        layers.push(new window.deck.ScatterplotLayer({
          id: "facilities",
          data: facilities,
          getPosition: (d) => [d.location.lon, d.location.lat],
          getFillColor: [16, 185, 129, 210],
          getRadius: 220,
          pickable: true
        }));
      }
      if (nearestMatches && nearestMatches.length) {
        layers.push(new window.deck.ScatterplotLayer({
          id: "nearest-matches",
          data: nearestMatches,
          getPosition: (d) => [d.facility.location.lon, d.facility.location.lat],
          getFillColor: [56, 189, 248, 230],
          getRadius: 320,
          pickable: true
        }));
      }
      if (uncoveredNodes && uncoveredNodes.length) {
        layers.push(new window.deck.ScatterplotLayer({
          id: "uncovered-demand",
          data: uncoveredNodes,
          getPosition: (d) => [d.demand_node.location.lon, d.demand_node.location.lat],
          getFillColor: [239, 68, 68, 230],
          getRadius: 280,
          pickable: true
        }));
      }
      if (routeGeojson && routeGeojson.features) {
        layers.push(new window.deck.GeoJsonLayer({
          id: "dispatch-routes",
          data: routeGeojson,
          stroked: true,
          filled: true,
          getLineColor: [56, 189, 248, 230],
          getFillColor: [245, 158, 11, 220],
          getLineWidth: 4,
          lineWidthMinPixels: 2,
          pointRadiusMinPixels: 5
        }));
      }
      deckgl.setProps({ layers });
    }

    let cachedFacilities = [];
    async function loadFacilities(btn) {
      const targetBtn = btn || document.getElementById("loadBtn");
      const t0 = performance.now();
      setBusy(targetBtn, true);
      try {
        const orgId = encodeURIComponent(getOrgId());
        const res = await fetch("/v1/facilities?org_id=" + orgId, { headers: authHeaders() });
        const data = await res.json();
        cachedFacilities = data.facilities || [];
        setKpis({
          facilities: cachedFacilities.length,
          latencyMs: performance.now() - t0
        });
        const summary = res.ok
          ? { org_id: data.org_id, count: cachedFacilities.length }
          : data;
        setOutput(JSON.stringify(summary, null, 2), res.ok ? "ok" : "error");
        renderLayers({ facilities: cachedFacilities });
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(targetBtn, false);
      }
    }

    document.getElementById("loadBtn").addEventListener("click", (ev) => {
      loadFacilities(ev.currentTarget);
    });

    document.getElementById("nearestBtn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      const t0 = performance.now();
      setBusy(btn, true);
      try {
        const orgId = getOrgId();
        const lat = parseFloat(document.getElementById("nearLat").value);
        const lon = parseFloat(document.getElementById("nearLon").value);
        const limit = parseInt(document.getElementById("nearLimit").value, 10) || 3;
        const res = await fetch("/v1/facilities/nearest", {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({ org_id: orgId, origin: { lat, lon }, limit })
        });
        const data = await res.json();
        setKpis({ latencyMs: performance.now() - t0 });
        setOutput(JSON.stringify(data, null, 2), res.ok ? "ok" : "error");
        renderLayers({ facilities: cachedFacilities, nearestMatches: data.matches || [] });
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(btn, false);
      }
    });

    document.getElementById("gapBtn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      const t0 = performance.now();
      setBusy(btn, true);
      try {
        const orgId = getOrgId();
        const radius = parseFloat(document.getElementById("radiusKm").value) || 10.0;
        const res = await fetch("/v1/coverage-gap", {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({
            org_id: orgId,
            demand_nodes: sampleDemands(orgId),
            service_radius_km: radius
          })
        });
        const data = await res.json();
        const total = data.total_demand_nodes || 0;
        const uncovered = data.uncovered_count || 0;
        const covPct = total > 0 ? Math.round(((total - uncovered) / total) * 100) + "%" : "--";
        setKpis({ coverage: covPct, latencyMs: performance.now() - t0 });
        setOutput(JSON.stringify(data, null, 2), res.ok ? "ok" : "error");
        renderLayers({
          facilities: cachedFacilities,
          uncoveredNodes: data.uncovered_nodes || []
        });
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(btn, false);
      }
    });

    document.getElementById("solveBtn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      const t0 = performance.now();
      const orgId = getOrgId();
      if (!cachedFacilities.length) {
        setOutput("Load facilities first.", "error");
        return;
      }
      setBusy(btn, true);
      try {
        const depotId = cachedFacilities[0].facility_id;
        const res = await fetch("/v1/dispatch/optimize?format=geojson", {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({
            org_id: orgId,
            depot_facility_id: depotId,
            vehicles: [
              { vehicle_id: "veh-1", capacity: 30 },
              { vehicle_id: "veh-2", capacity: 30 }
            ],
            stops: sampleDemands(orgId)
          })
        });
        const geojson = await res.json();
        let distKm = 0;
        for (const f of geojson.features || []) {
          if (f.properties && typeof f.properties.distance_km === "number") {
            distKm += f.properties.distance_km;
          }
        }
        setKpis({
          distance: distKm > 0 ? distKm.toFixed(1) + " km" : "--",
          latencyMs: performance.now() - t0
        });
        setOutput(JSON.stringify(geojson, null, 2), res.ok ? "ok" : "error");
        renderLayers({ facilities: cachedFacilities, routeGeojson: geojson });
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(btn, false);
      }
    });

    document.getElementById("h3Btn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      const t0 = performance.now();
      setBusy(btn, true);
      try {
        const orgId = encodeURIComponent(getOrgId());
        const res = await fetch("/v1/h3/summary?org_id=" + orgId, { headers: authHeaders() });
        const data = await res.json();
        setKpis({
          h3Cells: Array.isArray(data.cells) ? data.cells.length : "--",
          latencyMs: performance.now() - t0
        });
        setOutput(JSON.stringify(data, null, 2), res.ok ? "ok" : "error");
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(btn, false);
      }
    });

    document.getElementById("ingestBtn").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      const t0 = performance.now();
      const orgId = getOrgId();
      const raw = document.getElementById("ingestInput").value.trim();
      if (!raw) {
        setOutput("Paste a GeoJSON FeatureCollection first.", "error");
        return;
      }
      let geojson;
      try {
        geojson = JSON.parse(raw);
      } catch (err) {
        setOutput("Invalid JSON: " + err.message, "error");
        return;
      }
      setBusy(btn, true);
      try {
        const res = await fetch("/v1/facilities/ingest", {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({ org_id: orgId, geojson })
        });
        const data = await res.json();
        setKpis({ latencyMs: performance.now() - t0 });
        setOutput(JSON.stringify(data, null, 2), res.ok ? "ok" : "error");
        if (res.ok) await loadFacilities();
      } catch (err) {
        setOutput("Request failed: " + err.message, "error");
      } finally {
        setBusy(btn, false);
      }
    });
  </script>
</body>
</html>
"""
