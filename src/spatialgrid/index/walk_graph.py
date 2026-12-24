"""Tenant-isolated walking-network graph index for network-distance coverage."""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

from shapely.geometry import Point, box
from shapely.strtree import STRtree

from spatialgrid.exceptions import TenantIsolationError
from spatialgrid.geo_utils import haversine_km, haversine_km_pair
from spatialgrid.models import (
    GeoPoint,
    IngestWalkGraphRequest,
    WalkGraphNode,
)

_KM_PER_DEGREE_LAT = 110.574


@dataclass(frozen=True)
class WalkGraphView:
    """Immutable read-only view of one org's walking graph for solver use."""

    adjacency: dict[str, list[tuple[str, float]]]
    tree: STRtree
    node_ids: list[str]
    node_locations: dict[str, GeoPoint]

    def snap(self, lat: float, lon: float, max_snap_km: float) -> tuple[str, float] | None:
        """Return (node_id, haversine km) of the nearest graph node within range."""
        lat_pad = max_snap_km / _KM_PER_DEGREE_LAT
        cos_lat = max(0.01, abs(math.cos(math.radians(lat))))
        lon_pad = max_snap_km / (_KM_PER_DEGREE_LAT * cos_lat)
        window = box(lon - lon_pad, lat - lat_pad, lon + lon_pad, lat + lat_pad)
        candidates = self.tree.query(window)
        best: tuple[str, float] | None = None
        for idx in candidates:
            node_id = self.node_ids[int(idx)]
            loc = self.node_locations[node_id]
            dist = haversine_km_pair(lat, lon, loc.lat, loc.lon)
            if dist <= max_snap_km and (best is None or dist < best[1]):
                best = (node_id, dist)
        return best


class WalkGraphIndex:
    """Thread-safe per-org store of walking-network graphs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._views_by_org: dict[str, WalkGraphView] = {}
        self._edge_counts_by_org: dict[str, int] = {}

    def ingest_graph(self, request: IngestWalkGraphRequest) -> tuple[int, int]:
        """Replace the org's walking graph; returns (nodes_ingested, edges_ingested)."""
        node_locations = self._validated_locations(request.nodes, request.org_id)
        adjacency: dict[str, list[tuple[str, float]]] = {
            n.node_id: [] for n in request.nodes
        }
        for edge in request.edges:
            if edge.org_id != request.org_id:
                raise TenantIsolationError(
                    f"Edge '{edge.edge_id}' org_id '{edge.org_id}' "
                    f"does not match request org_id '{request.org_id}'."
                )
            length_km = edge.length_km or haversine_km(
                node_locations[edge.u], node_locations[edge.v]
            )
            adjacency[edge.u].append((edge.v, length_km))
            if edge.bidirectional:
                adjacency[edge.v].append((edge.u, length_km))

        node_ids = [n.node_id for n in request.nodes]
        view = WalkGraphView(
            adjacency=adjacency,
            tree=STRtree(
                [Point(loc.lon, loc.lat) for loc in node_locations.values()]
            ),
            node_ids=node_ids,
            node_locations=node_locations,
        )
        with self._lock:
            self._views_by_org[request.org_id] = view
            self._edge_counts_by_org[request.org_id] = len(request.edges)
        return len(request.nodes), len(request.edges)

    def _validated_locations(
        self, nodes: list[WalkGraphNode], org_id: str
    ) -> dict[str, GeoPoint]:
        locations: dict[str, GeoPoint] = {}
        for node in nodes:
            if node.org_id != org_id:
                raise TenantIsolationError(
                    f"Node '{node.node_id}' org_id '{node.org_id}' "
                    f"does not match request org_id '{org_id}'."
                )
            locations[node.node_id] = node.location
        return locations

    def graph_view(self, org_id: str) -> WalkGraphView | None:
        """Return the org's walking-graph view, or None if none ingested."""
        with self._lock:
            return self._views_by_org.get(org_id)

    def org_graph_counts(self) -> dict[str, dict[str, int]]:
        """Per-org totals of ingested walking-graph nodes and edges."""
        with self._lock:
            return {
                org_id: {
                    "nodes": len(view.node_ids),
                    "edges": self._edge_counts_by_org.get(org_id, 0),
                }
                for org_id, view in self._views_by_org.items()
            }
