"""Tests for transit network indexing, mobility tools, and persistence."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from spatialgrid.api import create_http_app
from spatialgrid.exceptions import (
    InvalidGeometryError,
    SpatialGridError,
    TenantIsolationError,
)
from spatialgrid.geo_utils import haversine_km
from spatialgrid.index import (
    TransitIndex,
    WalkGraphIndex,
    load_demand_nodes_geojson,
    load_transit_network_gtfs,
)
from spatialgrid.mcp_tools import (
    tool_corridor_congestion,
    tool_ingest_transit_network,
    tool_ingest_walk_graph,
    tool_interchange_analysis,
    tool_optimize_siting,
    tool_transit_coverage,
)
from spatialgrid.models import (
    CorridorCongestionRequest,
    CorridorSegment,
    DemandNode,
    GeoPoint,
    InterchangeAnalysisRequest,
    OptimizeSitingRequest,
    SitingCandidate,
    TransitCoverageRequest,
    TransitRoute,
    TransitStop,
)
from spatialgrid.solver import corridor_congestion, network_distances, optimize_siting
from spatialgrid.storage import SQLiteFacilityStore

ORG = "nairobi-demo"


def _stop(
    stop_id: str,
    lat: float,
    lon: float,
    *,
    category: str = "paratransit",
    modes: list[str] | None = None,
) -> TransitStop:
    return TransitStop(
        stop_id=stop_id,
        org_id=ORG,
        name=f"Stop {stop_id}",
        location=GeoPoint(lat=lat, lon=lon),
        category=category,  # type: ignore[arg-type]
        modes=modes or ["matatu"],
    )


def _demand(demand_id: str, lat: float, lon: float, units: int = 10) -> DemandNode:
    return DemandNode(
        demand_id=demand_id,
        org_id=ORG,
        location=GeoPoint(lat=lat, lon=lon),
        demand_units=units,
    )


def _network() -> tuple[list[TransitStop], list[TransitRoute]]:
    stops = [
        _stop("f1", -1.2921, 36.8285, category="formal", modes=["rail"]),
        _stop("f2", -1.3620, 36.9350, category="formal", modes=["rail"]),
        _stop("p1", -1.2835, 36.8166),
        _stop("p2", -1.3120, 36.7820),
        _stop("p3", -1.2635, 36.8110),
        _stop("p4", -1.2870, 36.8760),
    ]
    routes = [
        TransitRoute(
            route_id="r1",
            org_id=ORG,
            name="Rail line",
            category="formal",
            mode="rail",
            stop_ids=["f1", "f2"],
        ),
        TransitRoute(
            route_id="r2",
            org_id=ORG,
            name="Matatu line",
            category="paratransit",
            mode="matatu",
            stop_ids=["p1", "p2", "p3"],
        ),
    ]
    return stops, routes


def test_ingest_network_and_counts() -> None:
    index = TransitIndex()
    stops, routes = _network()
    assert index.ingest_network(stops, routes) == (6, 2)
    counts = index.org_transit_counts()
    assert counts == {ORG: {"stops": 6, "routes": 2}}
    assert index.get_stop(ORG, "p1") is not None
    assert index.get_route(ORG, "r1") is not None
    assert index.get_stop("other-org", "p1") is None


def test_ingest_route_referencing_unknown_stop_fails() -> None:
    index = TransitIndex()
    stops, _ = _network()
    bad_route = TransitRoute(
        route_id="bad",
        org_id=ORG,
        name="Bad route",
        category="paratransit",
        mode="matatu",
        stop_ids=["p1", "ghost-stop"],
    )
    with pytest.raises(SpatialGridError, match="unknown stops"):
        index.ingest_network(stops, [bad_route])


def test_ingest_multi_org_rejected() -> None:
    index = TransitIndex()
    stops, _ = _network()
    foreign = _stop("x1", -1.0, 36.0).model_copy(update={"org_id": "other-org"})
    with pytest.raises(TenantIsolationError):
        index.ingest_network(stops + [foreign], [])


def test_list_stops_filters() -> None:
    index = TransitIndex()
    stops, routes = _network()
    index.ingest_network(stops, routes)
    assert [s.stop_id for s in index.list_stops(ORG, category="formal")] == ["f1", "f2"]
    assert len(index.list_stops(ORG, modes=["rail"])) == 2
    assert len(index.list_stops(ORG)) == 6
    assert [r.route_id for r in index.list_routes(ORG)] == ["r1", "r2"]


def test_transit_coverage_known_answer() -> None:
    index = TransitIndex()
    stops, routes = _network()
    index.ingest_network(stops, routes)

    nodes = [
        _demand("d1", -1.2835, 36.8166, units=10),  # exactly on p1 (paratransit)
        _demand("d2", -1.2921, 36.8285, units=20),  # exactly on f1 (formal)
        _demand("d3", -1.0, 36.0, units=30),  # far away
    ]
    resp = index.transit_coverage(
        TransitCoverageRequest(org_id=ORG, demand_nodes=nodes, walk_distance_km=0.5)
    )
    assert resp.covered_count == 2
    assert resp.uncovered_count == 1
    assert resp.coverage_ratio == pytest.approx(2 / 3)
    assert resp.covered_demand_units == 30
    assert resp.uncovered_demand_units == 30
    assert [u.demand_node.demand_id for u in resp.uncovered_nodes] == ["d3"]

    by_cat = {b.category: b for b in resp.by_category}
    assert by_cat["paratransit"].covered_count == 1
    assert by_cat["formal"].covered_count == 1
    assert resp.paratransit_only_covered_count == 1
    assert resp.formal_only_covered_count == 1


def test_transit_coverage_filters_and_tenant() -> None:
    index = TransitIndex()
    stops, routes = _network()
    index.ingest_network(stops, routes)

    nodes = [_demand("d1", -1.2921, 36.8285)]  # on f1 (formal/rail)
    req = TransitCoverageRequest(
        org_id=ORG, demand_nodes=nodes, walk_distance_km=0.5, category="paratransit"
    )
    resp = index.transit_coverage(req)
    assert resp.covered_count == 0  # formal stop excluded by category filter

    req_modes = TransitCoverageRequest(
        org_id=ORG, demand_nodes=nodes, walk_distance_km=0.5, modes=["rail"]
    )
    assert index.transit_coverage(req_modes).covered_count == 1

    foreign = _demand("bad", -1.0, 36.0).model_copy(update={"org_id": "other"})
    with pytest.raises(TenantIsolationError):
        index.transit_coverage(
            TransitCoverageRequest(org_id=ORG, demand_nodes=[foreign], walk_distance_km=0.5)
        )


def test_interchange_analysis_known_answer() -> None:
    index = TransitIndex()
    stops, routes = _network()
    index.ingest_network(stops, routes)

    resp = index.interchange_analysis(
        InterchangeAnalysisRequest(org_id=ORG, max_walk_km=0.4)
    )
    assert resp.formal_stop_count == 2
    assert resp.paratransit_stop_count == 4
    assert len(resp.links) == 2

    by_formal = {link.formal_stop_id: link for link in resp.links}
    assert by_formal["f1"].paratransit_stop_id == "p1"
    expected_dist = haversine_km(
        GeoPoint(lat=-1.2921, lon=36.8285), GeoPoint(lat=-1.2835, lon=36.8166)
    )
    assert by_formal["f1"].transfer_distance_km == pytest.approx(expected_dist, abs=1e-3)
    # f2 (Syokimau) is far from all paratransit stops -> gap
    assert by_formal["f2"].connected is False
    assert resp.gap_count >= 1
    assert 0.0 <= resp.coordination_ratio <= 1.0


def _segment(
    seg_id: str, demand_vph: int, capacity_vph: int = 1600, free_flow: float = 50.0
) -> CorridorSegment:
    return CorridorSegment(
        segment_id=seg_id,
        org_id=ORG,
        name=f"Corridor {seg_id}",
        path=[
            GeoPoint(lat=-1.30, lon=36.81),
            GeoPoint(lat=-1.29, lon=36.83),
        ],
        lanes=2,
        capacity_vph=capacity_vph,
        free_flow_speed_kmh=free_flow,
        demand_vph=demand_vph,
    )


def test_corridor_congestion_bpr_math() -> None:
    # v/c = 1.0 -> speed = ff / (1 + 0.15) with default alpha=0.15, beta=4
    seg = _segment("s1", demand_vph=1600, capacity_vph=1600, free_flow=50.0)
    resp = corridor_congestion(CorridorCongestionRequest(org_id=ORG, segments=[seg]))
    assert len(resp.segments) == 1
    result = resp.segments[0]
    assert result.volume_capacity_ratio == pytest.approx(1.0)
    assert result.congested_speed_kmh == pytest.approx(50.0 / 1.15, abs=1e-3)
    assert result.level_of_service == "F"
    assert result.delay_min_per_km > 0.0
    assert resp.worst_segment_id == "s1"


def test_corridor_congestion_sorted_and_peak() -> None:
    segments = [
        _segment("low", demand_vph=400),
        _segment("high", demand_vph=2000),
    ]
    resp = corridor_congestion(
        CorridorCongestionRequest(org_id=ORG, segments=segments, peak_factor=1.0)
    )
    assert resp.segments[0].segment_id == "high"
    assert resp.segments[0].level_of_service == "F"
    assert resp.segments[1].level_of_service == "A"
    assert resp.congested_segment_count == 1

    with pytest.raises(TenantIsolationError):
        corridor_congestion(
            CorridorCongestionRequest(
                org_id=ORG,
                segments=[_segment("x", 100).model_copy(update={"org_id": "other"})],
            )
        )


def test_optimize_siting_greedy() -> None:
    # cand-a covers d1,d2 (30 units); cand-b covers d3 only (15); cand-c covers d2 only
    candidates = [
        SitingCandidate(
            candidate_id="cand-a",
            org_id=ORG,
            location=GeoPoint(lat=-1.30, lon=36.81),
        ),
        SitingCandidate(
            candidate_id="cand-b",
            org_id=ORG,
            location=GeoPoint(lat=-1.50, lon=36.50),
        ),
        SitingCandidate(
            candidate_id="cand-c",
            org_id=ORG,
            location=GeoPoint(lat=-1.301, lon=36.811),
        ),
    ]
    nodes = [
        _demand("d1", -1.30, 36.81, units=10),
        _demand("d2", -1.301, 36.811, units=20),
        _demand("d3", -1.50, 36.50, units=15),
    ]
    resp = optimize_siting(
        OptimizeSitingRequest(
            org_id=ORG,
            candidates=candidates,
            demand_nodes=nodes,
            k=2,
            coverage_radius_km=0.5,
        )
    )
    assert [p.candidate_id for p in resp.selected] == ["cand-a", "cand-b"]
    assert resp.selected[0].newly_covered_demand_units == 30
    assert resp.selected[1].newly_covered_demand_units == 15
    assert resp.covered_demand_units == 45
    assert resp.coverage_ratio == pytest.approx(1.0)

    bad_candidate = candidates[0].model_copy(
        update={"org_id": "other", "candidate_id": "bad"}
    )
    with pytest.raises(TenantIsolationError):
        optimize_siting(
            OptimizeSitingRequest(
                org_id=ORG,
                candidates=[bad_candidate],
                demand_nodes=nodes,
                k=1,
                coverage_radius_km=0.5,
            )
        )


def test_mcp_tool_functions() -> None:
    index = TransitIndex()
    stops, routes = _network()
    res = tool_ingest_transit_network(
        transit_index=index,
        org_id=ORG,
        stops=[s.model_dump() for s in stops],
        routes=[r.model_dump() for r in routes],
    )
    assert res["stops_ingested"] == 6
    assert res["routes_ingested"] == 2
    assert res["total_org_stops"] == 6

    cov = tool_transit_coverage(
        transit_index=index,
        org_id=ORG,
        demand_nodes=[_demand("d1", -1.2835, 36.8166).model_dump()],
        walk_distance_km=0.5,
    )
    assert cov["covered_count"] == 1

    inter = tool_interchange_analysis(transit_index=index, org_id=ORG, max_walk_km=0.4)
    assert inter["formal_stop_count"] == 2

    cong = tool_corridor_congestion(
        org_id=ORG, segments=[_segment("s1", 1600).model_dump()]
    )
    assert cong["segment_count"] == 1

    site = tool_optimize_siting(
        org_id=ORG,
        candidates=[
            {
                "candidate_id": "c1",
                "org_id": ORG,
                "location": {"lat": -1.2835, "lon": 36.8166},
            }
        ],
        demand_nodes=[_demand("d1", -1.2835, 36.8166).model_dump()],
        k=1,
        coverage_radius_km=0.5,
    )
    assert site["selected"][0]["candidate_id"] == "c1"


def test_transit_http_endpoints() -> None:
    app = create_http_app()
    client = TestClient(app)
    stops, routes = _network()

    resp = client.post(
        "/v1/transit/ingest",
        json={
            "org_id": ORG,
            "stops": [s.model_dump(mode="json") for s in stops],
            "routes": [r.model_dump(mode="json") for r in routes],
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["stops_ingested"] == 6

    stops_resp = client.get("/v1/transit/stops", params={"org_id": ORG})
    assert stops_resp.status_code == 200
    assert len(stops_resp.json()["stops"]) == 6

    formal_resp = client.get(
        "/v1/transit/stops", params={"org_id": ORG, "category": "formal"}
    )
    assert len(formal_resp.json()["stops"]) == 2

    routes_resp = client.get("/v1/transit/routes", params={"org_id": ORG})
    assert len(routes_resp.json()["routes"]) == 2

    cov_resp = client.post(
        "/v1/transit/coverage",
        json={
            "org_id": ORG,
            "demand_nodes": [_demand("d1", -1.2835, 36.8166).model_dump(mode="json")],
            "walk_distance_km": 0.5,
        },
    )
    assert cov_resp.status_code == 200
    assert cov_resp.json()["covered_count"] == 1

    inter_resp = client.post(
        "/v1/transit/interchanges", json={"org_id": ORG, "max_walk_km": 0.4}
    )
    assert inter_resp.status_code == 200
    assert inter_resp.json()["formal_stop_count"] == 2

    cong_resp = client.post(
        "/v1/corridors/congestion",
        json={
            "org_id": ORG,
            "segments": [_segment("s1", 1600).model_dump(mode="json")],
        },
    )
    assert cong_resp.status_code == 200
    assert cong_resp.json()["segments"][0]["level_of_service"] == "F"

    siting_resp = client.post(
        "/v1/siting/optimize",
        json={
            "org_id": ORG,
            "candidates": [
                {
                    "candidate_id": "c1",
                    "org_id": ORG,
                    "location": {"lat": -1.2835, "lon": 36.8166},
                }
            ],
            "demand_nodes": [_demand("d1", -1.2835, 36.8166).model_dump(mode="json")],
            "k": 1,
            "coverage_radius_km": 0.5,
        },
    )
    assert siting_resp.status_code == 200
    assert siting_resp.json()["selected"][0]["candidate_id"] == "c1"


def test_transit_persistence_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "transit.db"
    store = SQLiteFacilityStore(db_path)
    index = TransitIndex(store=store)
    stops, routes = _network()
    index.ingest_network(stops, routes)
    store.close()

    store2 = SQLiteFacilityStore(db_path)
    index2 = TransitIndex(store=store2)
    assert index2.org_transit_counts() == {ORG: {"stops": 6, "routes": 2}}
    assert index2.get_stop(ORG, "p1") is not None
    assert index2.get_route(ORG, "r2") is not None
    store2.close()


def test_nairobi_example_dataset_loads() -> None:
    examples_dir = Path(__file__).resolve().parent.parent / "examples"
    network = json.loads((examples_dir / "nairobi_transit_network.json").read_text())
    demand = json.loads((examples_dir / "nairobi_demand.geojson").read_text())
    corridors = json.loads((examples_dir / "nairobi_corridors.json").read_text())

    index = TransitIndex()
    res = tool_ingest_transit_network(
        transit_index=index,
        org_id=ORG,
        stops=network["stops"],
        routes=network["routes"],
    )
    assert res["stops_ingested"] == len(network["stops"])

    nodes = load_demand_nodes_geojson(demand, default_org_id=ORG)
    assert len(nodes) == len(demand["features"])

    cov = tool_transit_coverage(
        transit_index=index,
        org_id=ORG,
        demand_nodes=[n.model_dump() for n in nodes],
        walk_distance_km=0.6,
    )
    assert 0.0 <= cov["coverage_ratio"] <= 1.0

    cong = tool_corridor_congestion(org_id=ORG, segments=corridors["segments"])
    assert cong["segment_count"] == len(corridors["segments"])


_GTFS_STOPS = """stop_id,stop_name,stop_lat,stop_lon,location_type
s1,Kenyatta Ave,-1.2864,36.8172,0
s2,River Road,-1.2833,36.8236,0
s3,CBD Station,-1.2890,36.8210,1
s4,Bad Stop,not_a_lat,36.9,0
"""

_GTFS_ROUTES = """route_id,agency_id,route_short_name,route_long_name,route_type
r1,agencyX,44,Kenyatta Ave Shuttle,3
r2,agencyX,,Ghost Line,3
"""

_GTFS_TRIPS = """route_id,service_id,trip_id,direction_id,shape_id
r1,wk,t1,0,sh1
r1,wk,t2,1,sh2
r1,wk,t3,0,sh1
r2,wk,t9,0,
"""

_GTFS_STOP_TIMES = """trip_id,arrival_time,departure_time,stop_id,stop_sequence
t1,08:00:00,08:00:00,s1,1
t1,08:05:00,08:05:00,s2,2
t1,08:10:00,08:10:00,s3,3
t2,09:00:00,09:00:00,s3,1
t2,09:05:00,09:05:00,s1,2
t3,10:00:00,10:00:00,s1,1
t3,10:05:00,10:05:00,s2,2
t9,11:00:00,11:00:00,s1,1
"""

_GTFS_SHAPES = """shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence
sh1,-1.2864,36.8172,1
sh1,-1.2850,36.8200,2
sh1,-1.2833,36.8236,3
"""


def _write_gtfs_feed(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "stops.txt").write_text(_GTFS_STOPS, encoding="utf-8")
    (root / "routes.txt").write_text(_GTFS_ROUTES, encoding="utf-8")
    (root / "trips.txt").write_text(_GTFS_TRIPS, encoding="utf-8")
    (root / "stop_times.txt").write_text(_GTFS_STOP_TIMES, encoding="utf-8")
    (root / "shapes.txt").write_text(_GTFS_SHAPES, encoding="utf-8")
    return root


def _assert_feed_payload(payload: dict[str, Any]) -> None:
    stops = payload["stops"]
    routes = payload["routes"]
    assert {s["stop_id"] for s in stops} == {"s1", "s2", "s3"}
    assert all(s["category"] == "formal" for s in stops)
    assert all(s["h3_index"] for s in stops)
    assert next(s for s in stops if s["stop_id"] == "s3")["shelter"] is True

    assert [r["route_id"] for r in routes] == ["r1"]
    route = routes[0]
    assert route["mode"] == "bus"
    # Representative trip is t1 (longest sequence), not t2/t3.
    assert route["stop_ids"] == ["s1", "s2", "s3"]
    assert route["bidirectional"] is True
    assert len(route["geometry"]) == 3
    assert route["metadata"]["agency_id"] == "agencyX"
    assert next(s for s in stops if s["stop_id"] == "s1")["modes"] == ["bus"]

    assert any("s4" in note for note in payload["skipped"])
    assert any("r2" in note for note in payload["skipped"])


def test_load_gtfs_directory(tmp_path: Path) -> None:
    payload = load_transit_network_gtfs(_write_gtfs_feed(tmp_path / "feed"), ORG)
    _assert_feed_payload(payload)


def test_load_gtfs_zip(tmp_path: Path) -> None:
    feed_dir = _write_gtfs_feed(tmp_path / "feed")
    zip_path = tmp_path / "feed.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for table in feed_dir.iterdir():
            archive.write(table, f"nested/{table.name}")
    payload = load_transit_network_gtfs(zip_path, ORG)
    _assert_feed_payload(payload)


def test_load_gtfs_missing_required_file(tmp_path: Path) -> None:
    feed = _write_gtfs_feed(tmp_path / "feed")
    (feed / "stop_times.txt").unlink()
    with pytest.raises(InvalidGeometryError):
        load_transit_network_gtfs(feed, ORG)


def test_load_gtfs_non_feed_path(tmp_path: Path) -> None:
    bogus = tmp_path / "not_a_feed.txt"
    bogus.write_text("hello", encoding="utf-8")
    with pytest.raises(InvalidGeometryError):
        load_transit_network_gtfs(bogus, ORG)


def test_load_gtfs_paratransit_category(tmp_path: Path) -> None:
    payload = load_transit_network_gtfs(
        _write_gtfs_feed(tmp_path / "feed"), ORG, category="paratransit"
    )
    assert all(s["category"] == "paratransit" for s in payload["stops"])
    assert all(r["category"] == "paratransit" for r in payload["routes"])


def test_load_gtfs_end_to_end_ingest(tmp_path: Path) -> None:
    payload = load_transit_network_gtfs(_write_gtfs_feed(tmp_path / "feed"), ORG)
    index = TransitIndex()
    res = tool_ingest_transit_network(
        transit_index=index,
        org_id=ORG,
        stops=payload["stops"],
        routes=payload["routes"],
    )
    assert res["stops_ingested"] == 3
    assert res["routes_ingested"] == 1

    interchanges = tool_interchange_analysis(
        transit_index=index, org_id=ORG, max_walk_km=1.0
    )
    assert interchanges["org_id"] == ORG


_WALK_GRAPH_NODES = [
    {
        "node_id": f"n{r}{c}",
        "org_id": ORG,
        "location": {"lat": -1.290 + r * 0.01, "lon": 36.81 + c * 0.01},
    }
    for r in range(3)
    for c in range(3)
]
_WALK_GRAPH_EDGES = [
    {
        "edge_id": f"e-r{r}{c}",
        "org_id": ORG,
        "u": f"n{r}{c}",
        "v": f"n{r}{c + 1}",
        "length_km": 1.1,
    }
    for r in range(3)
    for c in range(2)
] + [
    {
        "edge_id": f"e-c{r}{c}",
        "org_id": ORG,
        "u": f"n{r}{c}",
        "v": f"n{r + 1}{c}",
        "length_km": 1.1,
    }
    for r in range(2)
    for c in range(3)
]


def _walk_graph_index() -> WalkGraphIndex:
    index = WalkGraphIndex()
    res = tool_ingest_walk_graph(
        walk_graph_index=index,
        org_id=ORG,
        nodes=_WALK_GRAPH_NODES,
        edges=_WALK_GRAPH_EDGES,
    )
    assert res["nodes_ingested"] == 9
    assert res["edges_ingested"] == 12
    return index


def test_ingest_walk_graph_and_snap() -> None:
    index = _walk_graph_index()
    view = index.graph_view(ORG)
    assert view is not None
    snap = view.snap(-1.2901, 36.8101, 0.5)
    assert snap is not None and snap[0] == "n00"
    assert view.snap(0.0, 0.0, 0.5) is None
    counts = index.org_graph_counts()[ORG]
    assert counts == {"nodes": 9, "edges": 12}


def test_ingest_walk_graph_validation() -> None:
    index = WalkGraphIndex()
    with pytest.raises(ValidationError):
        tool_ingest_walk_graph(
            walk_graph_index=index,
            org_id=ORG,
            nodes=_WALK_GRAPH_NODES,
            edges=[
                {"edge_id": "bad", "org_id": ORG, "u": "n00", "v": "ghost"}
            ],
        )
    with pytest.raises(SpatialGridError):
        tool_ingest_walk_graph(
            walk_graph_index=index,
            org_id=ORG,
            nodes=_WALK_GRAPH_NODES,
            edges=[
                {
                    "edge_id": "x",
                    "org_id": "other-org",
                    "u": "n00",
                    "v": "n01",
                }
            ],
        )
    assert index.graph_view(ORG) is None


def test_network_distances_dijkstra() -> None:
    adjacency = {
        "a": [("b", 1.0)],
        "b": [("a", 1.0), ("c", 1.0)],
        "c": [("b", 1.0)],
    }
    dist = network_distances(adjacency, {"a": (0.1, 0)}, cutoff_km=3.0)
    assert dist["a"] == (0.1, 0)
    assert dist["b"] == (1.1, 0)
    assert dist["c"] == (2.1, 0)
    # Cutoff trims nodes beyond the radius.
    dist = network_distances(adjacency, {"a": (0.1, 0)}, cutoff_km=1.5)
    assert "c" not in dist
    # Nearest source tag wins.
    dist = network_distances(
        adjacency, {"a": (0.0, 0), "c": (0.0, 1)}, cutoff_km=5.0
    )
    assert dist["b"] == (1.0, 0) or dist["b"] == (1.0, 1)


def test_transit_coverage_network_vs_haversine() -> None:
    # Formal stop at n00. d1 near n11 (2 edges = 2.2 km network, ~1.57 km
    # haversine), d2 near n12 (3 edges = 3.3 km network, ~2.48 km haversine).
    # At a 3.0 km radius haversine covers both; the network path misses d2.
    transit_index = TransitIndex()
    tool_ingest_transit_network(
        transit_index=transit_index,
        org_id=ORG,
        stops=[
            {
                "stop_id": "stop-a",
                "org_id": ORG,
                "name": "Grid Stop",
                "location": {"lat": -1.290, "lon": 36.810},
                "category": "formal",
                "modes": ["brt"],
            }
        ],
    )
    demand_nodes = [
        {
            "demand_id": "d1",
            "org_id": ORG,
            "location": {"lat": -1.280, "lon": 36.820},
            "demand_units": 10,
        },
        {
            "demand_id": "d2",
            "org_id": ORG,
            "location": {"lat": -1.280, "lon": 36.830},
            "demand_units": 20,
        },
    ]
    hav = tool_transit_coverage(
        transit_index=transit_index, org_id=ORG, demand_nodes=demand_nodes,
        walk_distance_km=3.0,
    )
    assert hav["impedance"] == "haversine"
    assert hav["covered_count"] == 2

    index = _walk_graph_index()
    net = tool_transit_coverage(
        transit_index=transit_index,
        org_id=ORG,
        demand_nodes=demand_nodes,
        walk_distance_km=3.0,
        impedance="network",
        walk_graph_index=index,
    )
    assert net["impedance"] == "network"
    assert net["covered_count"] == 1
    assert net["uncovered_count"] == 1
    assert net["uncovered_nodes"][0]["demand_node"]["demand_id"] == "d2"


def test_transit_coverage_network_requires_graph() -> None:
    transit_index = TransitIndex()
    with pytest.raises(SpatialGridError):
        tool_transit_coverage(
            transit_index=transit_index,
            org_id=ORG,
            demand_nodes=[
                {
                    "demand_id": "d1",
                    "org_id": ORG,
                    "location": {"lat": -1.290, "lon": 36.810},
                    "demand_units": 1,
                }
            ],
            impedance="network",
        )


def test_optimize_siting_network_vs_haversine() -> None:
    # Candidate at n11. d1 sits on n11; d2 sits on n22 — 1.57 km haversine
    # from the candidate but 2.2 km over the grid (two 1.1 km edges).
    # At a 1.7 km radius haversine covers both; network covers only d1.
    candidates = [
        {
            "candidate_id": "cand-n11",
            "org_id": ORG,
            "location": {"lat": -1.280, "lon": 36.820},
            "name": "Center",
        }
    ]
    demand_nodes = [
        {
            "demand_id": "d1",
            "org_id": ORG,
            "location": {"lat": -1.280, "lon": 36.820},
            "demand_units": 10,
        },
        {
            "demand_id": "d2",
            "org_id": ORG,
            "location": {"lat": -1.270, "lon": 36.830},
            "demand_units": 20,
        },
    ]
    hav = tool_optimize_siting(
        org_id=ORG,
        candidates=candidates,
        demand_nodes=demand_nodes,
        k=1,
        coverage_radius_km=1.7,
    )
    assert hav["impedance"] == "haversine"
    assert hav["covered_demand_units"] == 30

    index = _walk_graph_index()
    net = tool_optimize_siting(
        org_id=ORG,
        candidates=candidates,
        demand_nodes=demand_nodes,
        k=1,
        coverage_radius_km=1.7,
        impedance="network",
        walk_graph_index=index,
    )
    assert net["impedance"] == "network"
    assert net["covered_demand_units"] == 10


def test_optimize_siting_network_requires_graph() -> None:
    with pytest.raises(SpatialGridError):
        tool_optimize_siting(
            org_id=ORG,
            candidates=[
                {
                    "candidate_id": "c1",
                    "org_id": ORG,
                    "location": {"lat": -1.280, "lon": 36.820},
                }
            ],
            demand_nodes=[
                {
                    "demand_id": "d1",
                    "org_id": ORG,
                    "location": {"lat": -1.280, "lon": 36.820},
                    "demand_units": 1,
                }
            ],
            k=1,
            impedance="network",
        )
