#!/usr/bin/env python3
"""Build a spatialgrid walk-graph JSON artifact from OpenStreetMap.

Queries the Overpass API for walkable ``highway=*`` ways inside a bounding
box, then emits the flat ``{metadata, nodes, edges}`` contract consumed by
``ingest_walk_graph`` / ``--walk-graph``. Edges are undirected pairs of
consecutive way nodes; ``length_km`` is omitted so ingest recomputes exact
haversine lengths from node coordinates.

Requires: Python 3.11+ stdlib only, and network access to an Overpass
instance. Usage:

    python3 scripts/build_osm_walk_graph.py \
        --bbox -1.42,36.68,-1.17,36.93 \
        --org-id nairobi-demo \
        --output examples/nairobi_walk_graph_osm.json

OSM data is ODbL — keep "© OpenStreetMap contributors" attribution in
derived artifacts (see examples/MANIFEST.yaml).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.parse
import urllib.request
from itertools import pairwise
from pathlib import Path
from typing import Any

WALKABLE_HIGHWAYS = (
    "footway|path|pedestrian|residential|tertiary|tertiary_link|secondary|"
    "secondary_link|primary|primary_link|unclassified|living_street|steps|"
    "cycleway|corridor"
)
OVERPASS_URL = "https://overpass.kumi.systems/api/interpreter"
EARTH_RADIUS_KM = 6371.0088


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((la2 - la1) / 2) ** 2
        + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def fetch_overpass(
    bbox: tuple[float, float, float, float], timeout: int
) -> dict[str, Any]:
    south, west, north, east = bbox
    query = (
        f"[out:json][timeout:{timeout}];"
        f'(way["highway"~"^({WALKABLE_HIGHWAYS})$"]'
        f"({south},{west},{north},{east}););out body;>;out skel qt;"
    )
    req = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": "spatialgrid walk-graph builder"},
    )
    with urllib.request.urlopen(req, timeout=timeout + 30) as resp:
        payload: dict[str, Any] = json.loads(resp.read())
        return payload


def build_graph(
    payload: dict[str, Any], org_id: str, bbox: tuple[float, ...]
) -> dict[str, Any]:
    elements = payload["elements"]
    coords = {
        e["id"]: (e["lat"], e["lon"]) for e in elements if e["type"] == "node"
    }
    edges: dict[tuple[int, int], float] = {}
    used: set[int] = set()
    for el in elements:
        if el["type"] != "way":
            continue
        refs = el.get("nodes", [])
        for a, b in pairwise(refs):
            if a == b or a not in coords or b not in coords:
                continue
            w = haversine_km(coords[a], coords[b])
            if w <= 0.0 or w > 5.0:
                continue
            key = (a, b) if a < b else (b, a)
            if key not in edges or w < edges[key]:
                edges[key] = w
            used.add(a)
            used.add(b)

    node_ids = {nid: f"osm{nid}" for nid in sorted(used)}
    south, west, north, east = bbox
    return {
        "metadata": {
            "description": (
                "Real OSM-derived walking network (walkable highway classes, "
                "undirected edges, haversine edge lengths)."
            ),
            "source": f"OpenStreetMap via Overpass API ({OVERPASS_URL})",
            "osm_base_timestamp": payload.get("osm3s", {}).get(
                "timestamp_osm_base"
            ),
            "bbox": {
                "min_lat": south,
                "min_lon": west,
                "max_lat": north,
                "max_lon": east,
            },
            "synthetic": False,
        },
        "nodes": [
            {
                "node_id": node_ids[nid],
                "org_id": org_id,
                "location": {
                    "lat": round(coords[nid][0], 6),
                    "lon": round(coords[nid][1], 6),
                },
            }
            for nid in sorted(used)
        ],
        "edges": [
            {
                "edge_id": f"e{i:07d}",
                "org_id": org_id,
                "u": node_ids[u],
                "v": node_ids[v],
            }
            for i, (u, v) in enumerate(sorted(edges))
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--bbox",
        required=True,
        help="south,west,north,east (e.g. -1.42,36.68,-1.17,36.93)",
    )
    parser.add_argument("--org-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    bbox = tuple(float(x) for x in args.bbox.split(","))
    if len(bbox) != 4:
        parser.error("--bbox must have exactly 4 comma-separated values")

    payload = fetch_overpass(bbox, args.timeout)
    graph = build_graph(payload, args.org_id, bbox)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        json.dump(graph, fh, separators=(",", ":"))
    size_mb = args.output.stat().st_size / 1e6
    print(
        f"wrote {args.output}: {len(graph['nodes'])} nodes, "
        f"{len(graph['edges'])} edges, {size_mb:.1f} MB",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
