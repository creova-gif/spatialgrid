"""Deterministic MCP tool implementations and MCPServer factory for SpatialGrid."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

from spatialgrid.exceptions import SpatialGridError, TenantIsolationError
from spatialgrid.index import (
    SpatialIndex,
    TransitIndex,
    WalkGraphIndex,
    generate_synthetic_facilities,
    load_facilities_geojson,
)
from spatialgrid.models import (
    CorridorCongestionRequest,
    CorridorSegment,
    CoverageGapRequest,
    DemandNode,
    GeoPoint,
    ImpedanceMode,
    IngestGeoJSONResponse,
    IngestTransitNetworkRequest,
    IngestTransitNetworkResponse,
    IngestWalkGraphRequest,
    IngestWalkGraphResponse,
    InterchangeAnalysisRequest,
    NearestFacilitiesRequest,
    OptimizeDispatchRequest,
    OptimizeSitingRequest,
    SitingCandidate,
    TransitCategory,
    TransitCoverageRequest,
    TransitRoute,
    TransitStop,
    VehicleSpec,
    WalkGraphEdge,
    WalkGraphNode,
)
from spatialgrid.solver import corridor_congestion, optimize_dispatch, optimize_siting

logger = logging.getLogger("spatialgrid.mcp")


@contextmanager
def _log_tool_call(tool: str, org_id: str | None = None) -> Iterator[None]:
    """Emit structured observability logs for MCP tool invocations."""
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
        logger.warning(
            "tool=%s org_id=%s duration_ms=%.3f error_class=%s",
            tool,
            org_id or "-",
            duration_ms,
            type(exc).__name__,
            extra={
                "tool": tool,
                "org_id": org_id,
                "duration_ms": duration_ms,
                "error_class": type(exc).__name__,
            },
        )
        raise
    duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
    logger.info(
        "tool=%s org_id=%s duration_ms=%.3f",
        tool,
        org_id or "-",
        duration_ms,
        extra={
            "tool": tool,
            "org_id": org_id,
            "duration_ms": duration_ms,
        },
    )


def tool_healthcheck() -> dict[str, str]:
    """Return service health status for SpatialGrid."""
    with _log_tool_call("healthcheck"):
        return {"status": "ok", "service": "spatialgrid"}


def tool_nearest_facilities(
    index: SpatialIndex,
    org_id: str,
    lat: float,
    lon: float,
    limit: int = 5,
    max_distance_km: float | None = None,
    min_capacity: int = 0,
    facility_type: str | None = None,
) -> dict[str, Any]:
    """Find the nearest qualifying facilities to a geographic point."""
    with _log_tool_call("nearest_facilities", org_id=org_id):
        request = NearestFacilitiesRequest(
            org_id=org_id,
            origin=GeoPoint(lat=lat, lon=lon),
            limit=limit,
            max_distance_km=max_distance_km,
            min_capacity=min_capacity,
            facility_type=facility_type,
        )
        return index.nearest_facilities(request).model_dump()


def tool_coverage_gap(
    index: SpatialIndex,
    org_id: str,
    demand_nodes: list[dict[str, Any]],
    service_radius_km: float,
    min_facility_capacity: int = 0,
    facility_type: str | None = None,
) -> dict[str, Any]:
    """Identify demand nodes outside the service radius of qualifying facilities."""
    with _log_tool_call("coverage_gap", org_id=org_id):
        parsed_nodes = [DemandNode.model_validate(node) for node in demand_nodes]
        request = CoverageGapRequest(
            org_id=org_id,
            demand_nodes=parsed_nodes,
            service_radius_km=service_radius_km,
            min_facility_capacity=min_facility_capacity,
            facility_type=facility_type,
        )
        return index.coverage_gap(request).model_dump()


def tool_optimize_dispatch(
    index: SpatialIndex,
    org_id: str,
    depot_facility_id: str,
    vehicles: list[dict[str, Any]],
    stops: list[dict[str, Any]],
    time_limit_seconds: int = 5,
) -> dict[str, Any]:
    """Solve a Capacitated Vehicle Routing Problem (CVRP) from a depot facility."""
    with _log_tool_call("optimize_dispatch", org_id=org_id):
        depot = index.get_facility(org_id, depot_facility_id)
        if depot is None:
            raise SpatialGridError(
                f"Depot facility '{depot_facility_id}' not found for org '{org_id}'."
            )

        parsed_vehicles = [VehicleSpec.model_validate(vehicle) for vehicle in vehicles]
        parsed_stops = [DemandNode.model_validate(stop) for stop in stops]
        request = OptimizeDispatchRequest(
            org_id=org_id,
            depot_facility_id=depot_facility_id,
            vehicles=parsed_vehicles,
            stops=parsed_stops,
            time_limit_seconds=time_limit_seconds,
        )
        return optimize_dispatch(request, depot).model_dump()


def tool_ingest_geojson(
    index: SpatialIndex,
    org_id: str,
    geojson: dict[str, Any],
) -> dict[str, Any]:
    """Parse a GeoJSON FeatureCollection and index its facilities for an organization."""
    with _log_tool_call("ingest_geojson", org_id=org_id):
        facilities = load_facilities_geojson(geojson, default_org_id=org_id)
        ingested_count = index.add_facilities(facilities)
        total_org_facilities = index.org_facility_counts().get(org_id, 0)
        return IngestGeoJSONResponse(
            org_id=org_id,
            ingested_count=ingested_count,
            total_org_facilities=total_org_facilities,
        ).model_dump()


def tool_list_facilities(
    index: SpatialIndex,
    org_id: str,
    only_active: bool = False,
) -> dict[str, Any]:
    """List indexed facilities for an organization."""
    with _log_tool_call("list_facilities", org_id=org_id):
        return {
            "org_id": org_id,
            "facilities": [
                f.model_dump() for f in index.list_facilities(org_id, only_active=only_active)
            ],
        }


def tool_remove_facility(
    index: SpatialIndex,
    org_id: str,
    facility_id: str,
) -> dict[str, Any]:
    """Remove a facility from the spatial index for an organization."""
    with _log_tool_call("remove_facility", org_id=org_id):
        return {
            "org_id": org_id,
            "facility_id": facility_id,
            "removed": index.remove_facility(org_id, facility_id),
        }


def tool_ingest_transit_network(
    transit_index: TransitIndex,
    org_id: str,
    stops: list[dict[str, Any]],
    routes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ingest formal and paratransit stops/routes into the transit index."""
    with _log_tool_call("ingest_transit_network", org_id=org_id):
        request = IngestTransitNetworkRequest(
            org_id=org_id,
            stops=[TransitStop.model_validate(s) for s in stops],
            routes=[TransitRoute.model_validate(r) for r in (routes or [])],
        )
        for stop in request.stops:
            if stop.org_id != org_id:
                raise TenantIsolationError(
                    f"Stop '{stop.stop_id}' org_id '{stop.org_id}' "
                    f"does not match request org_id '{org_id}'."
                )
        for route in request.routes:
            if route.org_id != org_id:
                raise TenantIsolationError(
                    f"Route '{route.route_id}' org_id '{route.org_id}' "
                    f"does not match request org_id '{org_id}'."
                )
        stops_count, routes_count = transit_index.ingest_network(
            request.stops, request.routes
        )
        counts = transit_index.org_transit_counts().get(org_id, {"stops": 0, "routes": 0})
        return IngestTransitNetworkResponse(
            org_id=org_id,
            stops_ingested=stops_count,
            routes_ingested=routes_count,
            total_org_stops=counts["stops"],
            total_org_routes=counts["routes"],
        ).model_dump()


def tool_ingest_walk_graph(
    walk_graph_index: WalkGraphIndex,
    org_id: str,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> dict[str, Any]:
    """Ingest a walking-network graph (nodes + edges) for network-distance coverage."""
    with _log_tool_call("ingest_walk_graph", org_id=org_id):
        request = IngestWalkGraphRequest(
            org_id=org_id,
            nodes=[WalkGraphNode.model_validate(n) for n in nodes],
            edges=[WalkGraphEdge.model_validate(e) for e in edges],
        )
        nodes_count, edges_count = walk_graph_index.ingest_graph(request)
        counts = walk_graph_index.org_graph_counts().get(org_id, {"nodes": 0, "edges": 0})
        return IngestWalkGraphResponse(
            org_id=org_id,
            nodes_ingested=nodes_count,
            edges_ingested=edges_count,
            total_org_nodes=counts["nodes"],
            total_org_edges=counts["edges"],
        ).model_dump()


def tool_transit_coverage(
    transit_index: TransitIndex,
    org_id: str,
    demand_nodes: list[dict[str, Any]],
    walk_distance_km: float = 0.5,
    modes: list[str] | None = None,
    category: TransitCategory | None = None,
    impedance: ImpedanceMode = "haversine",
    snap_max_km: float = 0.5,
    walk_graph_index: WalkGraphIndex | None = None,
) -> dict[str, Any]:
    """Compute walking-distance transit coverage of demand nodes (formal vs paratransit split)."""
    with _log_tool_call("transit_coverage", org_id=org_id):
        request = TransitCoverageRequest(
            org_id=org_id,
            demand_nodes=[DemandNode.model_validate(n) for n in demand_nodes],
            walk_distance_km=walk_distance_km,
            modes=modes,
            category=category,
            impedance=impedance,
            snap_max_km=snap_max_km,
        )
        walk_graph = (
            walk_graph_index.graph_view(org_id)
            if (impedance == "network" and walk_graph_index is not None)
            else None
        )
        return transit_index.transit_coverage(request, walk_graph=walk_graph).model_dump()


def tool_interchange_analysis(
    transit_index: TransitIndex,
    org_id: str,
    max_walk_km: float = 0.4,
) -> dict[str, Any]:
    """Quantify transfer gaps between formal stops and the paratransit network."""
    with _log_tool_call("interchange_analysis", org_id=org_id):
        request = InterchangeAnalysisRequest(org_id=org_id, max_walk_km=max_walk_km)
        return transit_index.interchange_analysis(request).model_dump()


def tool_corridor_congestion(
    org_id: str,
    segments: list[dict[str, Any]],
    peak_factor: float = 1.0,
    bpr_alpha: float = 0.15,
    bpr_beta: float = 4.0,
) -> dict[str, Any]:
    """Model corridor congestion with the BPR volume-delay function."""
    with _log_tool_call("corridor_congestion", org_id=org_id):
        request = CorridorCongestionRequest(
            org_id=org_id,
            segments=[CorridorSegment.model_validate(s) for s in segments],
            peak_factor=peak_factor,
            bpr_alpha=bpr_alpha,
            bpr_beta=bpr_beta,
        )
        return corridor_congestion(request).model_dump()


def tool_optimize_siting(
    org_id: str,
    candidates: list[dict[str, Any]],
    demand_nodes: list[dict[str, Any]],
    k: int,
    coverage_radius_km: float = 0.5,
    impedance: ImpedanceMode = "haversine",
    snap_max_km: float = 0.5,
    walk_graph_index: WalkGraphIndex | None = None,
) -> dict[str, Any]:
    """Select k sites greedily maximizing demand coverage within a service radius."""
    with _log_tool_call("optimize_siting", org_id=org_id):
        request = OptimizeSitingRequest(
            org_id=org_id,
            candidates=[SitingCandidate.model_validate(c) for c in candidates],
            demand_nodes=[DemandNode.model_validate(n) for n in demand_nodes],
            k=k,
            coverage_radius_km=coverage_radius_km,
            impedance=impedance,
            snap_max_km=snap_max_km,
        )
        walk_graph = (
            walk_graph_index.graph_view(org_id)
            if (impedance == "network" and walk_graph_index is not None)
            else None
        )
        return optimize_siting(request, walk_graph=walk_graph).model_dump()


def tool_list_transit_stops(
    transit_index: TransitIndex,
    org_id: str,
    category: TransitCategory | None = None,
    modes: list[str] | None = None,
) -> dict[str, Any]:
    """List indexed transit stops for an organization."""
    with _log_tool_call("list_transit_stops", org_id=org_id):
        return {
            "org_id": org_id,
            "stops": [
                s.model_dump()
                for s in transit_index.list_stops(org_id, category=category, modes=modes)
            ],
        }


def tool_list_transit_routes(
    transit_index: TransitIndex,
    org_id: str,
) -> dict[str, Any]:
    """List indexed transit routes for an organization."""
    with _log_tool_call("list_transit_routes", org_id=org_id):
        return {
            "org_id": org_id,
            "routes": [r.model_dump() for r in transit_index.list_routes(org_id)],
        }


def create_mcp_server(
    index: SpatialIndex | None = None,
    transit_index: TransitIndex | None = None,
    walk_graph_index: WalkGraphIndex | None = None,
    seed_demo: bool = False,
) -> MCPServer:
    """Create and configure the SpatialGrid MCPServer with all deterministic spatial tools."""
    active_index = index if index is not None else SpatialIndex()
    active_transit = transit_index if transit_index is not None else TransitIndex()
    active_walk = walk_graph_index if walk_graph_index is not None else WalkGraphIndex()
    if seed_demo:
        active_index.add_facilities(
            generate_synthetic_facilities("demo-org", count=25, seed=42)
        )

    mcp = MCPServer("spatialgrid")

    @mcp.tool()
    def healthcheck() -> dict[str, str]:
        """Check SpatialGrid server health."""
        return tool_healthcheck()

    @mcp.tool()
    def nearest_facilities(
        org_id: str,
        lat: float,
        lon: float,
        limit: int = 5,
        max_distance_km: float | None = None,
        min_capacity: int = 0,
        facility_type: str | None = None,
    ) -> dict[str, Any]:
        """Find nearest facilities to (lat, lon) within optional distance/capacity/type filters."""
        return tool_nearest_facilities(
            index=active_index,
            org_id=org_id,
            lat=lat,
            lon=lon,
            limit=limit,
            max_distance_km=max_distance_km,
            min_capacity=min_capacity,
            facility_type=facility_type,
        )

    @mcp.tool()
    def coverage_gap(
        org_id: str,
        demand_nodes: list[dict[str, Any]],
        service_radius_km: float,
        min_facility_capacity: int = 0,
        facility_type: str | None = None,
    ) -> dict[str, Any]:
        """Compute uncovered demand nodes outside service_radius_km of qualifying facilities."""
        return tool_coverage_gap(
            index=active_index,
            org_id=org_id,
            demand_nodes=demand_nodes,
            service_radius_km=service_radius_km,
            min_facility_capacity=min_facility_capacity,
            facility_type=facility_type,
        )

    @mcp.tool()
    def optimize_dispatch(
        org_id: str,
        depot_facility_id: str,
        vehicles: list[dict[str, Any]],
        stops: list[dict[str, Any]],
        time_limit_seconds: int = 5,
    ) -> dict[str, Any]:
        """Solve capacitated vehicle routing (CVRP) for stops starting/ending at a depot."""
        return tool_optimize_dispatch(
            index=active_index,
            org_id=org_id,
            depot_facility_id=depot_facility_id,
            vehicles=vehicles,
            stops=stops,
            time_limit_seconds=time_limit_seconds,
        )

    @mcp.tool()
    def ingest_geojson(
        org_id: str,
        geojson: dict[str, Any],
    ) -> dict[str, Any]:
        """Ingest a GeoJSON FeatureCollection of Point facilities into the spatial index."""
        return tool_ingest_geojson(
            index=active_index,
            org_id=org_id,
            geojson=geojson,
        )

    @mcp.tool()
    def list_facilities(
        org_id: str,
        only_active: bool = False,
    ) -> dict[str, Any]:
        """List indexed facilities for an organization."""
        return tool_list_facilities(
            index=active_index,
            org_id=org_id,
            only_active=only_active,
        )

    @mcp.tool()
    def remove_facility(
        org_id: str,
        facility_id: str,
    ) -> dict[str, Any]:
        """Remove a facility from the spatial index for an organization."""
        return tool_remove_facility(
            index=active_index,
            org_id=org_id,
            facility_id=facility_id,
        )

    @mcp.tool()
    def ingest_transit_network(
        org_id: str,
        stops: list[dict[str, Any]],
        routes: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Ingest formal + paratransit transit stops and routes into the transit index."""
        return tool_ingest_transit_network(
            transit_index=active_transit,
            org_id=org_id,
            stops=stops,
            routes=routes,
        )

    @mcp.tool()
    def list_transit_stops(
        org_id: str,
        category: TransitCategory | None = None,
        modes: list[str] | None = None,
    ) -> dict[str, Any]:
        """List transit stops for an organization (optional category/mode filters)."""
        return tool_list_transit_stops(
            transit_index=active_transit,
            org_id=org_id,
            category=category,
            modes=modes,
        )

    @mcp.tool()
    def list_transit_routes(org_id: str) -> dict[str, Any]:
        """List transit routes for an organization."""
        return tool_list_transit_routes(transit_index=active_transit, org_id=org_id)

    @mcp.tool()
    def ingest_walk_graph(
        org_id: str,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Ingest a walking-network graph (nodes + edges) for network-distance impedance."""
        return tool_ingest_walk_graph(
            walk_graph_index=active_walk,
            org_id=org_id,
            nodes=nodes,
            edges=edges,
        )

    @mcp.tool()
    def transit_coverage(
        org_id: str,
        demand_nodes: list[dict[str, Any]],
        walk_distance_km: float = 0.5,
        modes: list[str] | None = None,
        category: TransitCategory | None = None,
        impedance: ImpedanceMode = "haversine",
        snap_max_km: float = 0.5,
    ) -> dict[str, Any]:
        """Compute walking-distance transit coverage with formal-vs-paratransit split."""
        return tool_transit_coverage(
            transit_index=active_transit,
            org_id=org_id,
            demand_nodes=demand_nodes,
            walk_distance_km=walk_distance_km,
            modes=modes,
            category=category,
            impedance=impedance,
            snap_max_km=snap_max_km,
            walk_graph_index=active_walk,
        )

    @mcp.tool()
    def interchange_analysis(
        org_id: str,
        max_walk_km: float = 0.4,
    ) -> dict[str, Any]:
        """Quantify formal-to-paratransit transfer distance and feeder gaps."""
        return tool_interchange_analysis(
            transit_index=active_transit,
            org_id=org_id,
            max_walk_km=max_walk_km,
        )

    @mcp.tool()
    def corridor_congestion(
        org_id: str,
        segments: list[dict[str, Any]],
        peak_factor: float = 1.0,
        bpr_alpha: float = 0.15,
        bpr_beta: float = 4.0,
    ) -> dict[str, Any]:
        """Model corridor congestion with the deterministic BPR volume-delay function."""
        return tool_corridor_congestion(
            org_id=org_id,
            segments=segments,
            peak_factor=peak_factor,
            bpr_alpha=bpr_alpha,
            bpr_beta=bpr_beta,
        )

    @mcp.tool()
    def optimize_siting(
        org_id: str,
        candidates: list[dict[str, Any]],
        demand_nodes: list[dict[str, Any]],
        k: int,
        coverage_radius_km: float = 0.5,
        impedance: ImpedanceMode = "haversine",
        snap_max_km: float = 0.5,
    ) -> dict[str, Any]:
        """Select k sites greedily maximizing demand coverage (maximal covering location)."""
        return tool_optimize_siting(
            org_id=org_id,
            candidates=candidates,
            demand_nodes=demand_nodes,
            k=k,
            coverage_radius_km=coverage_radius_km,
            impedance=impedance,
            snap_max_km=snap_max_km,
            walk_graph_index=active_walk,
        )

    return mcp
