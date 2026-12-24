"""Shared Pydantic v2 domain models for SpatialGrid."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class GeoPoint(BaseModel):
    """WGS84 geographic coordinate."""

    lat: float = Field(..., ge=-90.0, le=90.0, description="Latitude in decimal degrees.")
    lon: float = Field(..., ge=-180.0, le=180.0, description="Longitude in decimal degrees.")


class Facility(BaseModel):
    """A physical facility (warehouse, depot, substation, hub) indexed in SpatialGrid."""

    facility_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    location: GeoPoint
    capacity: int = Field(..., ge=0, description="Available capacity units.")
    facility_type: str = Field(default="warehouse", min_length=1, max_length=64)
    active: bool = Field(default=True)
    h3_index: str | None = Field(default=None, description="H3 cell ID at configured resolution.")
    metadata: dict[str, Any] = Field(default_factory=dict)


class DemandNode(BaseModel):
    """A customer, stop, or service demand location."""

    demand_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    location: GeoPoint
    demand_units: int = Field(..., ge=0)
    priority: int = Field(default=1, ge=1, le=10)
    time_window_start_min: int | None = Field(default=None, ge=0)
    time_window_end_min: int | None = Field(default=None, ge=0)
    service_time_min: int = Field(default=0, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_time_window(self) -> DemandNode:
        if (
            self.time_window_start_min is not None
            and self.time_window_end_min is not None
            and self.time_window_start_min > self.time_window_end_min
        ):
            raise ValueError(
                f"time_window_start_min ({self.time_window_start_min}) must be <= "
                f"time_window_end_min ({self.time_window_end_min})"
            )
        return self


class VehicleSpec(BaseModel):
    """A dispatch vehicle starting and ending at a depot facility."""

    vehicle_id: str = Field(..., min_length=1, max_length=128)
    capacity: int = Field(..., gt=0)
    max_distance_km: float | None = Field(default=None, gt=0.0)
    avg_speed_kmh: float = Field(default=40.0, gt=0.0)
    max_duration_min: int | None = Field(default=None, gt=0)


class NearestFacilitiesRequest(BaseModel):
    """Input contract for the nearest_facilities deterministic tool."""

    org_id: str = Field(..., min_length=1)
    origin: GeoPoint
    limit: int = Field(default=5, ge=1, le=100)
    max_distance_km: float | None = Field(default=None, gt=0.0)
    min_capacity: int = Field(default=0, ge=0)
    facility_type: str | None = Field(default=None)
    only_active: bool = Field(default=True)


class FacilityMatch(BaseModel):
    """A ranked facility match with exact geodesic distance."""

    facility: Facility
    distance_km: float = Field(..., ge=0.0)
    h3_ring_distance: int | None = Field(default=None, ge=0)


class IngestGeoJSONResponse(BaseModel):
    """Output contract for ingest_geojson."""

    org_id: str
    ingested_count: int = Field(..., ge=0)
    total_org_facilities: int = Field(..., ge=0)


class NearestFacilitiesResponse(BaseModel):
    """Output contract for nearest_facilities."""

    org_id: str
    origin: GeoPoint
    matches: list[FacilityMatch]
    query_time_ms: float = Field(..., ge=0.0)


class CoverageGapRequest(BaseModel):
    """Input contract for the coverage_gap deterministic tool."""

    org_id: str = Field(..., min_length=1)
    demand_nodes: list[DemandNode] = Field(..., min_length=1, max_length=10_000)
    service_radius_km: float = Field(..., gt=0.0)
    min_facility_capacity: int = Field(default=0, ge=0)
    facility_type: str | None = Field(default=None)


class UncoveredDemand(BaseModel):
    """A demand node outside the service radius of any qualifying facility."""

    demand_node: DemandNode
    nearest_facility_id: str | None = None
    nearest_distance_km: float | None = Field(default=None, ge=0.0)


class CoverageGapResponse(BaseModel):
    """Output contract for coverage_gap."""

    org_id: str
    total_demand_nodes: int = Field(..., ge=0)
    covered_count: int = Field(..., ge=0)
    uncovered_count: int = Field(..., ge=0)
    coverage_ratio: float = Field(..., ge=0.0, le=1.0)
    uncovered_demand_units: int = Field(..., ge=0)
    uncovered_nodes: list[UncoveredDemand]
    query_time_ms: float = Field(..., ge=0.0)


class OptimizeDispatchRequest(BaseModel):
    """Input contract for the optimize_dispatch deterministic OR-Tools CVRP solver."""

    org_id: str = Field(..., min_length=1)
    depot_facility_id: str = Field(..., min_length=1)
    vehicles: list[VehicleSpec] = Field(..., min_length=1, max_length=100)
    stops: list[DemandNode] = Field(..., min_length=1, max_length=500)
    time_limit_seconds: int = Field(default=5, ge=1, le=60)

    @field_validator("stops")
    @classmethod
    def _validate_same_org_stops(cls, stops: list[DemandNode]) -> list[DemandNode]:
        if not stops:
            raise ValueError("stops must not be empty")
        seen_ids: set[str] = set()
        for stop in stops:
            if stop.demand_id in seen_ids:
                raise ValueError(f"Duplicate demand_id in stops: '{stop.demand_id}'")
            seen_ids.add(stop.demand_id)
        return stops


class RouteStop(BaseModel):
    """A single ordered stop on a vehicle route."""

    demand_id: str
    location: GeoPoint
    demand_units: int = Field(..., ge=0)
    cumulative_load: int = Field(..., ge=0)
    cumulative_distance_km: float = Field(..., ge=0.0)
    arrival_time_min: int | None = Field(default=None, ge=0)


class VehicleRoute(BaseModel):
    """A solved, geometrically valid vehicle route."""

    vehicle_id: str
    depot_facility_id: str
    stops: list[RouteStop]
    total_load: int = Field(..., ge=0)
    vehicle_capacity: int = Field(..., gt=0)
    total_distance_km: float = Field(..., ge=0.0)


class OptimizeDispatchResponse(BaseModel):
    """Output contract for optimize_dispatch."""

    org_id: str
    depot_facility_id: str
    solver_status: Literal["OPTIMAL", "FEASIBLE"]
    routes: list[VehicleRoute]
    total_distance_km: float = Field(..., ge=0.0)
    total_demand_served: int = Field(..., ge=0)
    geometrically_valid: bool
    capacity_valid: bool
    solve_time_ms: float = Field(..., ge=0.0)


TransitCategory = Literal["formal", "paratransit"]

ImpedanceMode = Literal["haversine", "network"]


class TransitStop(BaseModel):
    """A transit boarding/alighting point (BRT station, matatu stage, terminus, stop)."""

    stop_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    location: GeoPoint
    category: TransitCategory = Field(default="paratransit")
    modes: list[str] = Field(
        default_factory=list,
        description="Modes served at this stop, e.g. ['brt'], ['matatu'], ['boda'].",
    )
    shelter: bool = Field(default=False)
    capacity_per_hour: int | None = Field(default=None, ge=0)
    h3_index: str | None = Field(default=None, description="H3 cell ID at configured resolution.")
    metadata: dict[str, Any] = Field(default_factory=dict)


class TransitRoute(BaseModel):
    """A transit service route (formal BRT/rail or informal paratransit corridor)."""

    route_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    category: TransitCategory = Field(default="paratransit")
    mode: str = Field(default="minibus", min_length=1, max_length=64)
    stop_ids: list[str] = Field(..., min_length=2)
    headway_minutes: float | None = Field(default=None, gt=0.0)
    fare_usd: float | None = Field(default=None, ge=0.0)
    bidirectional: bool = Field(default=True)
    geometry: list[GeoPoint] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CorridorSegment(BaseModel):
    """A road corridor segment for deterministic BPR traffic modeling."""

    segment_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    path: list[GeoPoint] = Field(..., min_length=2)
    lanes: int = Field(default=2, ge=1, le=16)
    capacity_vph: int = Field(..., gt=0, description="Directional capacity, vehicles per hour.")
    free_flow_speed_kmh: float = Field(..., gt=0.0, le=140.0)
    demand_vph: int = Field(..., ge=0, description="Observed/estimated directional demand, vph.")
    metadata: dict[str, Any] = Field(default_factory=dict)


class IngestTransitNetworkRequest(BaseModel):
    """Input contract for the ingest_transit_network tool."""

    org_id: str = Field(..., min_length=1)
    stops: list[TransitStop] = Field(..., min_length=1, max_length=50_000)
    routes: list[TransitRoute] = Field(default_factory=list, max_length=10_000)

    @field_validator("stops")
    @classmethod
    def _validate_unique_stop_ids(cls, stops: list[TransitStop]) -> list[TransitStop]:
        seen: set[str] = set()
        for stop in stops:
            if stop.stop_id in seen:
                raise ValueError(f"Duplicate stop_id in stops: '{stop.stop_id}'")
            seen.add(stop.stop_id)
        return stops

    @field_validator("routes")
    @classmethod
    def _validate_unique_route_ids(cls, routes: list[TransitRoute]) -> list[TransitRoute]:
        seen: set[str] = set()
        for route in routes:
            if route.route_id in seen:
                raise ValueError(f"Duplicate route_id in routes: '{route.route_id}'")
        return routes


class IngestTransitNetworkResponse(BaseModel):
    """Output contract for ingest_transit_network."""

    org_id: str
    stops_ingested: int = Field(..., ge=0)
    routes_ingested: int = Field(..., ge=0)
    total_org_stops: int = Field(..., ge=0)
    total_org_routes: int = Field(..., ge=0)


class WalkGraphNode(BaseModel):
    """A vertex in a walking network graph (street junction or path vertex)."""

    node_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    location: GeoPoint
    metadata: dict[str, Any] = Field(default_factory=dict)


class WalkGraphEdge(BaseModel):
    """A link between two walking-graph nodes (street segment or footpath)."""

    edge_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    u: str = Field(..., min_length=1, description="Endpoint node_id.")
    v: str = Field(..., min_length=1, description="Endpoint node_id.")
    length_km: float | None = Field(
        default=None,
        gt=0.0,
        description="Edge length in km; defaults to haversine distance between endpoints.",
    )
    bidirectional: bool = Field(default=True)
    metadata: dict[str, Any] = Field(default_factory=dict)


class IngestWalkGraphRequest(BaseModel):
    """Input contract for the ingest_walk_graph tool."""

    org_id: str = Field(..., min_length=1)
    nodes: list[WalkGraphNode] = Field(..., min_length=2, max_length=500_000)
    edges: list[WalkGraphEdge] = Field(..., min_length=1, max_length=500_000)

    @field_validator("nodes")
    @classmethod
    def _validate_unique_node_ids(cls, nodes: list[WalkGraphNode]) -> list[WalkGraphNode]:
        seen: set[str] = set()
        for node in nodes:
            if node.node_id in seen:
                raise ValueError(f"Duplicate node_id in nodes: '{node.node_id}'")
            seen.add(node.node_id)
        return nodes

    @field_validator("edges")
    @classmethod
    def _validate_unique_edge_ids(cls, edges: list[WalkGraphEdge]) -> list[WalkGraphEdge]:
        seen: set[str] = set()
        for edge in edges:
            if edge.edge_id in seen:
                raise ValueError(f"Duplicate edge_id in edges: '{edge.edge_id}'")
            seen.add(edge.edge_id)
        return edges

    @model_validator(mode="after")
    def _validate_edge_endpoints(self) -> IngestWalkGraphRequest:
        node_ids = {n.node_id for n in self.nodes}
        for edge in self.edges:
            if edge.u == edge.v:
                raise ValueError(f"Self-loop edge '{edge.edge_id}' (u == v).")
            for endpoint in (edge.u, edge.v):
                if endpoint not in node_ids:
                    raise ValueError(
                        f"Edge '{edge.edge_id}' references unknown node '{endpoint}'."
                    )
        return self


class IngestWalkGraphResponse(BaseModel):
    """Output contract for ingest_walk_graph."""

    org_id: str
    nodes_ingested: int = Field(..., ge=0)
    edges_ingested: int = Field(..., ge=0)
    total_org_nodes: int = Field(..., ge=0)
    total_org_edges: int = Field(..., ge=0)


class TransitCoverageRequest(BaseModel):
    """Input contract for the transit_coverage deterministic tool."""

    org_id: str = Field(..., min_length=1)
    demand_nodes: list[DemandNode] = Field(..., min_length=1, max_length=10_000)
    walk_distance_km: float = Field(default=0.5, gt=0.0, le=3.0)
    modes: list[str] | None = Field(
        default=None, description="Restrict coverage to stops serving any of these modes."
    )
    category: TransitCategory | None = Field(default=None)
    impedance: ImpedanceMode = Field(
        default="haversine",
        description=(
            "Walking-access distance model: 'haversine' straight-line or "
            "'network' shortest path over an ingested walk graph."
        ),
    )
    snap_max_km: float = Field(
        default=0.5,
        gt=0.0,
        le=5.0,
        description="Max haversine distance to snap points/stops onto the walk graph.",
    )


class TransitCoverageByCategory(BaseModel):
    """Coverage breakdown for one transit category (formal or paratransit)."""

    category: TransitCategory
    covered_count: int = Field(..., ge=0)
    covered_demand_units: int = Field(..., ge=0)


class UncoveredTransitDemand(BaseModel):
    """A demand node beyond walking distance of any qualifying transit stop."""

    demand_node: DemandNode
    nearest_stop_id: str | None = None
    nearest_stop_distance_km: float | None = Field(default=None, ge=0.0)


class TransitCoverageResponse(BaseModel):
    """Output contract for transit_coverage."""

    org_id: str
    walk_distance_km: float = Field(..., gt=0.0)
    impedance: ImpedanceMode = Field(
        default="haversine",
        description="Distance model used for the walking-access radius.",
    )
    total_demand_nodes: int = Field(..., ge=0)
    covered_count: int = Field(..., ge=0)
    uncovered_count: int = Field(..., ge=0)
    coverage_ratio: float = Field(..., ge=0.0, le=1.0)
    covered_demand_units: int = Field(..., ge=0)
    uncovered_demand_units: int = Field(..., ge=0)
    by_category: list[TransitCoverageByCategory]
    formal_only_covered_count: int = Field(
        ..., ge=0, description="Nodes covered by formal transit but not by paratransit."
    )
    paratransit_only_covered_count: int = Field(
        ..., ge=0, description="Nodes covered by paratransit but not by formal transit."
    )
    uncovered_nodes: list[UncoveredTransitDemand]
    query_time_ms: float = Field(..., ge=0.0)


class InterchangeAnalysisRequest(BaseModel):
    """Input contract for the interchange_analysis tool (formal/paratransit coordination)."""

    org_id: str = Field(..., min_length=1)
    max_walk_km: float = Field(default=0.4, gt=0.0, le=3.0)


class InterchangeLink(BaseModel):
    """Nearest transfer opportunity between a formal stop and the paratransit network."""

    formal_stop_id: str
    formal_stop_name: str
    paratransit_stop_id: str
    paratransit_stop_name: str
    transfer_distance_km: float = Field(..., ge=0.0)
    connected: bool


class InterchangeAnalysisResponse(BaseModel):
    """Output contract for interchange_analysis."""

    org_id: str
    max_walk_km: float = Field(..., gt=0.0)
    formal_stop_count: int = Field(..., ge=0)
    paratransit_stop_count: int = Field(..., ge=0)
    connected_count: int = Field(..., ge=0)
    gap_count: int = Field(..., ge=0)
    coordination_ratio: float = Field(
        ..., ge=0.0, le=1.0, description="Share of formal stops with a paratransit feeder in range."
    )
    mean_transfer_distance_km: float | None = Field(default=None, ge=0.0)
    links: list[InterchangeLink]
    query_time_ms: float = Field(..., ge=0.0)


class CorridorCongestionRequest(BaseModel):
    """Input contract for the corridor_congestion deterministic BPR traffic model."""

    org_id: str = Field(..., min_length=1)
    segments: list[CorridorSegment] = Field(..., min_length=1, max_length=5_000)
    peak_factor: float = Field(default=1.0, gt=0.0, le=5.0)
    bpr_alpha: float = Field(default=0.15, ge=0.0, le=2.0)
    bpr_beta: float = Field(default=4.0, ge=0.5, le=10.0)

    @field_validator("segments")
    @classmethod
    def _validate_unique_segment_ids(
        cls, segments: list[CorridorSegment]
    ) -> list[CorridorSegment]:
        seen: set[str] = set()
        for seg in segments:
            if seg.segment_id in seen:
                raise ValueError(f"Duplicate segment_id in segments: '{seg.segment_id}'")
            seen.add(seg.segment_id)
        return segments


LevelOfService = Literal["A", "B", "C", "D", "E", "F"]


class SegmentCongestion(BaseModel):
    """BPR-modeled congestion result for a single corridor segment."""

    segment_id: str
    name: str
    length_km: float = Field(..., ge=0.0)
    demand_vph: int = Field(..., ge=0)
    effective_demand_vph: float = Field(..., ge=0.0)
    capacity_vph: int = Field(..., gt=0)
    volume_capacity_ratio: float = Field(..., ge=0.0)
    free_flow_speed_kmh: float = Field(..., gt=0.0)
    congested_speed_kmh: float = Field(..., gt=0.0)
    delay_min_per_km: float = Field(..., ge=0.0)
    level_of_service: LevelOfService


class CorridorCongestionResponse(BaseModel):
    """Output contract for corridor_congestion."""

    org_id: str
    peak_factor: float = Field(..., gt=0.0)
    segment_count: int = Field(..., ge=0)
    congested_segment_count: int = Field(
        ..., ge=0, description="Segments at LOS E or F (v/c ratio >= 0.9)."
    )
    mean_volume_capacity_ratio: float = Field(..., ge=0.0)
    worst_segment_id: str | None = None
    segments: list[SegmentCongestion]
    query_time_ms: float = Field(..., ge=0.0)


class SitingCandidate(BaseModel):
    """A candidate site for a new stop, terminus, or depot."""

    candidate_id: str = Field(..., min_length=1, max_length=128)
    org_id: str = Field(..., min_length=1, max_length=128)
    location: GeoPoint
    name: str | None = Field(default=None, max_length=256)
    metadata: dict[str, Any] = Field(default_factory=dict)


class OptimizeSitingRequest(BaseModel):
    """Input contract for optimize_siting (greedy maximal-covering location)."""

    org_id: str = Field(..., min_length=1)
    candidates: list[SitingCandidate] = Field(..., min_length=1, max_length=2_000)
    demand_nodes: list[DemandNode] = Field(..., min_length=1, max_length=10_000)
    k: int = Field(..., ge=1, le=100)
    coverage_radius_km: float = Field(default=0.5, gt=0.0, le=10.0)
    impedance: ImpedanceMode = Field(
        default="haversine",
        description=(
            "Coverage distance model: 'haversine' straight-line or 'network' "
            "shortest path over an ingested walk graph."
        ),
    )
    snap_max_km: float = Field(
        default=0.5,
        gt=0.0,
        le=5.0,
        description="Max haversine distance to snap points onto the walk graph.",
    )

    @field_validator("candidates")
    @classmethod
    def _validate_unique_candidate_ids(
        cls, candidates: list[SitingCandidate]
    ) -> list[SitingCandidate]:
        seen: set[str] = set()
        for cand in candidates:
            if cand.candidate_id in seen:
                raise ValueError(f"Duplicate candidate_id in candidates: '{cand.candidate_id}'")
            seen.add(cand.candidate_id)
        return candidates

    @field_validator("demand_nodes")
    @classmethod
    def _validate_unique_demand_ids(
        cls, demand_nodes: list[DemandNode]
    ) -> list[DemandNode]:
        seen: set[str] = set()
        for node in demand_nodes:
            if node.demand_id in seen:
                raise ValueError(f"Duplicate demand_id in demand_nodes: '{node.demand_id}'")
            seen.add(node.demand_id)
        return demand_nodes


class SitePick(BaseModel):
    """One selected site and the marginal demand it newly covers."""

    rank: int = Field(..., ge=1)
    candidate_id: str
    location: GeoPoint
    newly_covered_demand_units: int = Field(..., ge=0)
    newly_covered_node_ids: list[str]


class OptimizeSitingResponse(BaseModel):
    """Output contract for optimize_siting."""

    org_id: str
    coverage_radius_km: float = Field(..., gt=0.0)
    impedance: ImpedanceMode = Field(
        default="haversine",
        description="Distance model used for the coverage radius.",
    )
    selected: list[SitePick]
    covered_demand_units: int = Field(..., ge=0)
    total_demand_units: int = Field(..., ge=0)
    coverage_ratio: float = Field(..., ge=0.0, le=1.0)
    solve_time_ms: float = Field(..., ge=0.0)


class BenchmarkCaseResult(BaseModel):
    """Result for a single query in the benchmark suite."""

    case_id: str
    category: Literal[
        "nearest_facilities",
        "coverage_gap",
        "optimize_dispatch",
        "transit_coverage",
        "interchange_analysis",
        "corridor_congestion",
        "optimize_siting",
    ]
    spatialgrid_valid: bool
    baseline_valid: bool
    spatialgrid_latency_ms: float = Field(..., ge=0.0)
    optimality_gap_pct: float | None = None


class BenchmarkSummary(BaseModel):
    """Aggregated metrics from the deterministic benchmark suite."""

    total_queries: int = Field(..., ge=1)
    spatialgrid_geometric_validity_pct: float = Field(..., ge=0.0, le=100.0)
    baseline_geometric_validity_pct: float = Field(..., ge=0.0, le=100.0)
    p95_latency_ms: float = Field(..., ge=0.0)
    mean_optimality_gap_pct: float = Field(..., ge=0.0)
    max_optimality_gap_pct: float = Field(..., ge=0.0)
    cases: list[BenchmarkCaseResult]
