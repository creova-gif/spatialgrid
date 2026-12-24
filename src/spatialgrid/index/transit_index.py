"""Tenant-isolated transit network index (formal + paratransit) for SpatialGrid."""

from __future__ import annotations

import math
import threading
import time

from shapely.geometry import Point, box
from shapely.strtree import STRtree

from spatialgrid.exceptions import SpatialGridError, TenantIsolationError
from spatialgrid.geo_utils import haversine_km_pair
from spatialgrid.index.geo import DEFAULT_H3_RESOLUTION, point_to_h3
from spatialgrid.index.walk_graph import WalkGraphView
from spatialgrid.models import (
    InterchangeAnalysisRequest,
    InterchangeAnalysisResponse,
    InterchangeLink,
    TransitCategory,
    TransitCoverageByCategory,
    TransitCoverageRequest,
    TransitCoverageResponse,
    TransitRoute,
    TransitStop,
    UncoveredTransitDemand,
)
from spatialgrid.solver.walking import network_distances
from spatialgrid.storage import SQLiteFacilityStore

_KM_PER_DEGREE_LAT = 110.574


def _candidate_indices_within_km(
    tree: STRtree,
    total_count: int,
    origin_lat: float,
    origin_lon: float,
    radius_km: float,
) -> list[int]:
    """Return candidate indices from STRtree within a conservative bounding box."""
    deg_lat = (radius_km / _KM_PER_DEGREE_LAT) * 1.05 + 0.01
    cos_lat = math.cos(math.radians(origin_lat))
    if cos_lat < 0.05 or deg_lat >= 90.0:
        return list(range(total_count))

    deg_lon = (radius_km / (_KM_PER_DEGREE_LAT * cos_lat)) * 1.05 + 0.01
    min_lon = origin_lon - deg_lon
    max_lon = origin_lon + deg_lon
    if min_lon < -180.0 or max_lon > 180.0:
        return list(range(total_count))

    bbox = box(min_lon, origin_lat - deg_lat, max_lon, origin_lat + deg_lat)
    return [int(idx) for idx in tree.query(bbox)]


class TransitIndex:
    """In-memory, tenant-isolated index of transit stops and routes.

    Formal (BRT/rail/scheduled bus) and paratransit (matatu, danfo, tro-tro,
    boda, minibus taxi) networks are indexed together so that coordination
    tools can reason across both layers with exact geodesic distances.
    """

    def __init__(
        self,
        h3_resolution: int = DEFAULT_H3_RESOLUTION,
        store: SQLiteFacilityStore | None = None,
    ) -> None:
        self._h3_resolution = h3_resolution
        self._store = store
        self._lock = threading.RLock()
        self._stops_by_org: dict[str, dict[str, TransitStop]] = {}
        self._stop_lists_by_org: dict[str, list[TransitStop]] = {}
        self._routes_by_org: dict[str, dict[str, TransitRoute]] = {}
        self._trees_by_org: dict[str, STRtree] = {}

        if self._store is not None:
            stops, routes = self._store.load_all_transit()
            if stops or routes:
                with self._lock:
                    self._index_loaded_network(stops, routes)

    def _index_loaded_network(self, stops: list[TransitStop], routes: list[TransitRoute]) -> None:
        """Bulk-load a persisted network, grouping by org without re-validation."""
        for stop in stops:
            h3_cell = point_to_h3(stop.location, self._h3_resolution)
            indexed = stop.model_copy(update={"h3_index": h3_cell})
            self._stops_by_org.setdefault(stop.org_id, {})[stop.stop_id] = indexed
        for route in routes:
            self._routes_by_org.setdefault(route.org_id, {})[route.route_id] = route
        for org_id in self._stops_by_org:
            self._rebuild_org_tree(org_id)

    def _rebuild_org_tree(self, org_id: str) -> None:
        """Rebuild the Shapely STRtree of stop points for a single organization."""
        stops = list(self._stops_by_org.get(org_id, {}).values())
        if stops:
            self._stop_lists_by_org[org_id] = stops
            geoms = [Point(s.location.lon, s.location.lat) for s in stops]
            self._trees_by_org[org_id] = STRtree(geoms)
        else:
            self._stops_by_org.pop(org_id, None)
            self._stop_lists_by_org.pop(org_id, None)
            self._trees_by_org.pop(org_id, None)

    def ingest_network(
        self,
        stops: list[TransitStop],
        routes: list[TransitRoute],
    ) -> tuple[int, int]:
        """Index stops and routes, validating references and tenant consistency."""
        org_ids = {s.org_id for s in stops} | {r.org_id for r in routes}
        if len(org_ids) != 1:
            raise TenantIsolationError(
                f"Transit network ingest must target exactly one org_id, got {sorted(org_ids)}."
            )

        with self._lock:
            batch_stop_ids: dict[str, set[str]] = {}
            for stop in stops:
                batch_stop_ids.setdefault(stop.org_id, set()).add(stop.stop_id)
            for route in routes:
                org_stop_ids = self._stops_by_org.get(route.org_id, {})
                known = set(org_stop_ids) | batch_stop_ids.get(route.org_id, set())
                missing = [sid for sid in route.stop_ids if sid not in known]
                if missing:
                    raise SpatialGridError(
                        f"Route '{route.route_id}' references unknown stops: {missing[:5]}"
                    )

            indexed_stops: list[TransitStop] = []
            for stop in stops:
                h3_cell = point_to_h3(stop.location, self._h3_resolution)
                indexed = stop.model_copy(update={"h3_index": h3_cell})
                self._stops_by_org.setdefault(stop.org_id, {})[stop.stop_id] = indexed
                indexed_stops.append(indexed)

            affected_orgs = {s.org_id for s in stops}
            for org_id in affected_orgs:
                self._rebuild_org_tree(org_id)

            for route in routes:
                self._routes_by_org.setdefault(route.org_id, {})[route.route_id] = route

            if self._store is not None:
                self._store.upsert_transit_network(indexed_stops, routes)

        return len(stops), len(routes)

    def list_stops(
        self,
        org_id: str,
        category: TransitCategory | None = None,
        modes: list[str] | None = None,
    ) -> list[TransitStop]:
        """Return stops for org_id sorted by stop_id, optionally filtered."""
        with self._lock:
            stops = self._stop_lists_by_org.get(org_id, [])
            if category is not None:
                stops = [s for s in stops if s.category == category]
            if modes is not None:
                wanted = set(modes)
                stops = [s for s in stops if wanted.intersection(s.modes)]
            return sorted(stops, key=lambda s: s.stop_id)

    def list_routes(self, org_id: str) -> list[TransitRoute]:
        """Return routes for org_id sorted by route_id."""
        with self._lock:
            routes = self._routes_by_org.get(org_id, {})
            return sorted(routes.values(), key=lambda r: r.route_id)

    def get_stop(self, org_id: str, stop_id: str) -> TransitStop | None:
        """Return a stop for the given org_id, or None if absent."""
        with self._lock:
            return self._stops_by_org.get(org_id, {}).get(stop_id)

    def get_route(self, org_id: str, route_id: str) -> TransitRoute | None:
        """Return a route for the given org_id, or None if absent."""
        with self._lock:
            return self._routes_by_org.get(org_id, {}).get(route_id)

    def _nearest_stops(
        self,
        stops: list[TransitStop],
        tree: STRtree | None,
        point_lat: float,
        point_lon: float,
    ) -> tuple[TransitStop | None, float | None]:
        """Return (nearest stop, exact distance km) within a stop list + optional tree."""
        if not stops:
            return None, None
        if tree is None or len(stops) <= 8:
            best: TransitStop | None = None
            best_dist = math.inf
            for stop in stops:
                dist = haversine_km_pair(stop.location.lat, stop.location.lon, point_lat, point_lon)
                if dist < best_dist or (
                    dist == best_dist and best is not None and stop.stop_id < best.stop_id
                ):
                    best_dist = dist
                    best = stop
            return best, (best_dist if best is not None else None)

        query_pt = Point(point_lon, point_lat)
        approx_idx = int(tree.nearest(query_pt))
        approx_dist = haversine_km_pair(
            stops[approx_idx].location.lat, stops[approx_idx].location.lon, point_lat, point_lon
        )
        candidate_indices = _candidate_indices_within_km(
            tree, len(stops), point_lat, point_lon, approx_dist
        )
        if approx_idx not in candidate_indices:
            candidate_indices.append(approx_idx)

        best = None
        best_dist = math.inf
        for idx in candidate_indices:
            stop = stops[idx]
            dist = haversine_km_pair(
                stop.location.lat, stop.location.lon, point_lat, point_lon
            )
            if dist < best_dist or (
                dist == best_dist and best is not None and stop.stop_id < best.stop_id
            ):
                best_dist = dist
                best = stop
        return best, (best_dist if best is not None else None)

    def _filtered_tree(
        self,
        org_id: str,
        qualifying: list[TransitStop],
    ) -> STRtree | None:
        """Return the org STRtree when it matches the qualifying set, else build one."""
        org_stops = self._stop_lists_by_org.get(org_id, [])
        existing = self._trees_by_org.get(org_id)
        if len(qualifying) == len(org_stops) and existing is not None:
            return existing
        if not qualifying:
            return None
        return STRtree([Point(s.location.lon, s.location.lat) for s in qualifying])

    def _network_nearest(
        self,
        stops: list[TransitStop],
        demand_snaps: dict[str, tuple[str, float] | None],
        request: TransitCoverageRequest,
        walk_graph: WalkGraphView,
        stop_snaps: dict[str, tuple[str, float] | None],
    ) -> dict[str, tuple[TransitStop, float]]:
        """Map demand_id -> (nearest stop, network walk km) over the walk graph.

        Network walk distance = demand snap leg + graph shortest path + stop
        snap leg. ``stop_snaps`` is a caller-shared stop_id -> snap cache so
        each stop is snapped exactly once across category passes; stops that
        fail to snap within ``snap_max_km`` are unreachable via the network.
        """
        sources: dict[str, tuple[float, int]] = {}
        for idx, stop in enumerate(stops):
            snap = stop_snaps.get(stop.stop_id)
            if snap is None:
                continue
            node_id, leg_km = snap
            prev = sources.get(node_id)
            if prev is None or (leg_km, idx) < prev:
                sources[node_id] = (leg_km, idx)
        distances = network_distances(
            walk_graph.adjacency, sources, request.walk_distance_km
        )
        result: dict[str, tuple[TransitStop, float]] = {}
        for demand_id, snap in demand_snaps.items():
            if snap is None:
                continue
            node_id, leg_km = snap
            hit = distances.get(node_id)
            if hit is None:
                continue
            total_km = leg_km + hit[0]
            if total_km <= request.walk_distance_km:
                result[demand_id] = (stops[hit[1]], total_km)
        return result

    def transit_coverage(
        self,
        request: TransitCoverageRequest,
        walk_graph: WalkGraphView | None = None,
    ) -> TransitCoverageResponse:
        """Compute walking-distance coverage of demand nodes by transit stops."""
        start = time.perf_counter()

        with self._lock:
            org_stops = list(self._stop_lists_by_org.get(request.org_id, []))

            for node in request.demand_nodes:
                if node.org_id != request.org_id:
                    raise TenantIsolationError(
                        f"Demand node '{node.demand_id}' org_id '{node.org_id}' "
                        f"does not match request org_id '{request.org_id}'."
                    )

            qualifying = org_stops
            if request.category is not None:
                qualifying = [s for s in qualifying if s.category == request.category]
            if request.modes is not None:
                wanted = set(request.modes)
                qualifying = [s for s in qualifying if wanted.intersection(s.modes)]

            qualifying_tree = self._filtered_tree(request.org_id, qualifying)

            formal_stops = [s for s in org_stops if s.category == "formal"]
            paratransit_stops = [s for s in org_stops if s.category == "paratransit"]
            formal_tree = STRtree(
                [Point(s.location.lon, s.location.lat) for s in formal_stops]
            ) if formal_stops else None
            paratransit_tree = STRtree(
                [Point(s.location.lon, s.location.lat) for s in paratransit_stops]
            ) if paratransit_stops else None

            net_maps: (
                tuple[
                    dict[str, tuple[TransitStop, float]],
                    dict[str, tuple[TransitStop, float]],
                    dict[str, tuple[TransitStop, float]],
                ]
                | None
            ) = None
            if request.impedance == "network":
                if walk_graph is None:
                    raise SpatialGridError(
                        "Network impedance requested but no walk graph is ingested "
                        f"for org '{request.org_id}'."
                    )
                demand_snaps = {
                    n.demand_id: walk_graph.snap(
                        n.location.lat, n.location.lon, request.snap_max_km
                    )
                    for n in request.demand_nodes
                }
                stop_snaps = {
                    s.stop_id: walk_graph.snap(
                        s.location.lat, s.location.lon, request.snap_max_km
                    )
                    for s in org_stops
                }
                formal_map = self._network_nearest(
                    formal_stops, demand_snaps, request, walk_graph, stop_snaps
                )
                paratransit_map = self._network_nearest(
                    paratransit_stops, demand_snaps, request, walk_graph, stop_snaps
                )
                if request.modes is None:
                    # Unfiltered/category-only qualifying set is exactly the
                    # formal/paratransit union — derive it instead of running a
                    # third full-graph Dijkstra. Formal wins ties deterministically.
                    if request.category is None:
                        nearest_map: dict[str, tuple[TransitStop, float]] = {}
                        for demand_id in demand_snaps:
                            f = formal_map.get(demand_id)
                            p = paratransit_map.get(demand_id)
                            if f is not None and (p is None or f[1] <= p[1]):
                                nearest_map[demand_id] = f
                            elif p is not None:
                                nearest_map[demand_id] = p
                    else:
                        nearest_map = (
                            formal_map
                            if request.category == "formal"
                            else paratransit_map
                        )
                else:
                    nearest_map = self._network_nearest(
                        qualifying, demand_snaps, request, walk_graph, stop_snaps
                    )
                net_maps = (nearest_map, formal_map, paratransit_map)

            uncovered_nodes: list[UncoveredTransitDemand] = []
            covered_count = 0
            covered_demand_units = 0
            formal_covered_count = 0
            formal_covered_units = 0
            paratransit_covered_count = 0
            paratransit_covered_units = 0
            formal_only_count = 0
            paratransit_only_count = 0

            for node in request.demand_nodes:
                if net_maps is not None:
                    nearest_stop, nearest_dist = net_maps[0].get(
                        node.demand_id, (None, None)
                    )
                    _, formal_dist = net_maps[1].get(node.demand_id, (None, None))
                    _, paratransit_dist = net_maps[2].get(node.demand_id, (None, None))
                else:
                    nearest_stop, nearest_dist = self._nearest_stops(
                        qualifying, qualifying_tree, node.location.lat, node.location.lon
                    )
                    _, formal_dist = self._nearest_stops(
                        formal_stops, formal_tree, node.location.lat, node.location.lon
                    )
                    _, paratransit_dist = self._nearest_stops(
                        paratransit_stops,
                        paratransit_tree,
                        node.location.lat,
                        node.location.lon,
                    )
                covered = nearest_dist is not None and nearest_dist <= request.walk_distance_km
                if covered:
                    covered_count += 1
                    covered_demand_units += node.demand_units
                else:
                    uncovered_nodes.append(
                        UncoveredTransitDemand(
                            demand_node=node,
                            nearest_stop_id=(
                                nearest_stop.stop_id if nearest_stop is not None else None
                            ),
                            nearest_stop_distance_km=nearest_dist,
                        )
                    )

                formal_ok = (
                    formal_dist is not None and formal_dist <= request.walk_distance_km
                )
                paratransit_ok = (
                    paratransit_dist is not None
                    and paratransit_dist <= request.walk_distance_km
                )
                if formal_ok:
                    formal_covered_count += 1
                    formal_covered_units += node.demand_units
                if paratransit_ok:
                    paratransit_covered_count += 1
                    paratransit_covered_units += node.demand_units
                if formal_ok and not paratransit_ok:
                    formal_only_count += 1
                if paratransit_ok and not formal_ok:
                    paratransit_only_count += 1

        total_nodes = len(request.demand_nodes)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        return TransitCoverageResponse(
            org_id=request.org_id,
            walk_distance_km=request.walk_distance_km,
            impedance=request.impedance,
            total_demand_nodes=total_nodes,
            covered_count=covered_count,
            uncovered_count=total_nodes - covered_count,
            coverage_ratio=covered_count / total_nodes if total_nodes > 0 else 0.0,
            covered_demand_units=covered_demand_units,
            uncovered_demand_units=(
                sum(n.demand_node.demand_units for n in uncovered_nodes)
            ),
            by_category=[
                TransitCoverageByCategory(
                    category="formal",
                    covered_count=formal_covered_count,
                    covered_demand_units=formal_covered_units,
                ),
                TransitCoverageByCategory(
                    category="paratransit",
                    covered_count=paratransit_covered_count,
                    covered_demand_units=paratransit_covered_units,
                ),
            ],
            formal_only_covered_count=formal_only_count,
            paratransit_only_covered_count=paratransit_only_count,
            uncovered_nodes=uncovered_nodes,
            query_time_ms=elapsed_ms,
        )

    def interchange_analysis(
        self, request: InterchangeAnalysisRequest
    ) -> InterchangeAnalysisResponse:
        """Quantify transfer quality between formal and paratransit stop networks."""
        start = time.perf_counter()

        with self._lock:
            org_stops = self._stop_lists_by_org.get(request.org_id, [])
            formal_stops = [s for s in org_stops if s.category == "formal"]
            paratransit_stops = [s for s in org_stops if s.category == "paratransit"]

        paratransit_tree = (
            STRtree([Point(s.location.lon, s.location.lat) for s in paratransit_stops])
            if paratransit_stops
            else None
        )

        links: list[InterchangeLink] = []
        for formal_stop in sorted(formal_stops, key=lambda s: s.stop_id):
            nearest_pt, dist = self._nearest_stops(
                paratransit_stops,
                paratransit_tree,
                formal_stop.location.lat,
                formal_stop.location.lon,
            )
            if nearest_pt is None or dist is None:
                continue
            links.append(
                InterchangeLink(
                    formal_stop_id=formal_stop.stop_id,
                    formal_stop_name=formal_stop.name,
                    paratransit_stop_id=nearest_pt.stop_id,
                    paratransit_stop_name=nearest_pt.name,
                    transfer_distance_km=round(dist, 6),
                    connected=dist <= request.max_walk_km,
                )
            )

        links.sort(key=lambda link: (link.transfer_distance_km, link.formal_stop_id))
        connected_count = sum(1 for link in links if link.connected)
        formal_count = len(formal_stops)
        mean_distance = (
            sum(link.transfer_distance_km for link in links) / len(links) if links else None
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        return InterchangeAnalysisResponse(
            org_id=request.org_id,
            max_walk_km=request.max_walk_km,
            formal_stop_count=formal_count,
            paratransit_stop_count=len(paratransit_stops),
            connected_count=connected_count,
            gap_count=len(links) - connected_count,
            coordination_ratio=(
                connected_count / len(links) if links else 0.0
            ),
            mean_transfer_distance_km=mean_distance,
            links=links,
            query_time_ms=elapsed_ms,
        )

    def org_transit_counts(self) -> dict[str, dict[str, int]]:
        """Return indexed stop/route counts keyed by org_id."""
        with self._lock:
            return {
                org_id: {
                    "stops": len(self._stop_lists_by_org.get(org_id, [])),
                    "routes": len(self._routes_by_org.get(org_id, {})),
                }
                for org_id in sorted(
                    set(self._stop_lists_by_org) | set(self._routes_by_org)
                )
            }




