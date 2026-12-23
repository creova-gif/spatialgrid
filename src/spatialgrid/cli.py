"""Command-line interface for SpatialGrid."""

from __future__ import annotations

import argparse
import json
import math
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import uvicorn

from spatialgrid.api import create_http_app
from spatialgrid.benchmarks import format_benchmark_markdown, run_benchmark_suite
from spatialgrid.index import (
    SpatialIndex,
    TransitIndex,
    WalkGraphIndex,
    generate_synthetic_facilities,
    load_demand_nodes_geojson,
    load_facilities_geojson,
    load_transit_network_gtfs,
)
from spatialgrid.mcp_tools import (
    create_mcp_server,
    tool_corridor_congestion,
    tool_coverage_gap,
    tool_ingest_transit_network,
    tool_ingest_walk_graph,
    tool_interchange_analysis,
    tool_nearest_facilities,
    tool_optimize_dispatch,
    tool_optimize_siting,
    tool_transit_coverage,
)
from spatialgrid.storage import SQLiteFacilityStore


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spatialgrid",
        description="Neuro-symbolic spatial reasoning engine CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_parser = subparsers.add_parser("serve", help="Run the SpatialGrid MCP server.")
    serve_parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Seed the server index with 25 synthetic demo-org facilities.",
    )
    serve_parser.add_argument(
        "--facilities-geojson",
        type=Path,
        default=None,
        help="Optional path to a GeoJSON FeatureCollection file to load on startup.",
    )
    serve_parser.add_argument(
        "--org-id",
        type=str,
        default="default",
        help="Default org_id for --facilities-geojson (default: 'default').",
    )
    serve_parser.add_argument(
        "--state-file",
        type=Path,
        default=None,
        help="Optional path to a SpatialIndex snapshot file to load/save on startup.",
    )
    serve_parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional path to a SQLite database file for persistent facility storage.",
    )
    serve_parser.add_argument(
        "--transit-network",
        type=Path,
        default=None,
        help="Optional path to a JSON file with 'stops'/'routes' to load on startup.",
    )
    serve_parser.add_argument(
        "--gtfs",
        type=Path,
        default=None,
        help="Optional path to a GTFS feed (directory or .zip) to load on startup.",
    )
    serve_parser.add_argument(
        "--walk-graph",
        type=Path,
        default=None,
        help="Optional path to a walk-graph JSON file ('nodes'/'edges') for network impedance.",
    )

    serve_http_parser = subparsers.add_parser(
        "serve-http",
        help="Run the SpatialGrid Starlette HTTP API gateway.",
    )
    serve_http_parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    serve_http_parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Port to listen on (default: 8080).",
    )
    serve_http_parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional path to a SQLite database file for persistent facility storage.",
    )
    serve_http_parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Seed the server index with 25 synthetic demo-org facilities.",
    )
    serve_http_parser.add_argument(
        "--facilities-geojson",
        type=Path,
        default=None,
        help="Optional path to a GeoJSON FeatureCollection file to load on startup.",
    )
    serve_http_parser.add_argument(
        "--org-id",
        type=str,
        default="default",
        help="Default org_id for --facilities-geojson (default: 'default').",
    )
    serve_http_parser.add_argument(
        "--require-auth",
        action="store_true",
        help="Require SPATIALGRID_API_KEYS env var (JSON token->org_id map) to be configured.",
    )
    serve_http_parser.add_argument(
        "--rate-limit-rpm",
        type=int,
        default=None,
        help="Optional per-org requests-per-minute limit for /v1/* endpoints.",
    )
    serve_http_parser.add_argument(
        "--transit-network",
        type=Path,
        default=None,
        help="Optional path to a JSON file with 'stops'/'routes' to load on startup.",
    )
    serve_http_parser.add_argument(
        "--gtfs",
        type=Path,
        default=None,
        help="Optional path to a GTFS feed (directory or .zip) to load on startup.",
    )
    serve_http_parser.add_argument(
        "--walk-graph",
        type=Path,
        default=None,
        help="Optional path to a walk-graph JSON file ('nodes'/'edges') for network impedance.",
    )

    benchmark_parser = subparsers.add_parser(
        "benchmark",
        help="Run the deterministic SpatialGrid benchmark suite.",
    )
    benchmark_parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the benchmark summary JSON.",
    )
    benchmark_parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for benchmark generation (default: 42).",
    )

    subparsers.add_parser(
        "demo",
        help=(
            "Run an end-to-end demo across nearest_facilities, coverage_gap, and optimize_dispatch."
        ),
    )

    transit_demo_parser = subparsers.add_parser(
        "transit-demo",
        help="Run an end-to-end transit/mobility demo over a network JSON dataset.",
    )
    transit_demo_parser.add_argument(
        "--transit-network",
        type=Path,
        default=None,
        help=(
            "Path to a JSON file with 'stops'/'routes' "
            "(e.g. examples/nairobi_transit_network.json)."
        ),
    )
    transit_demo_parser.add_argument(
        "--gtfs",
        type=Path,
        default=None,
        help="Path to a GTFS feed (directory or .zip); combinable with --transit-network.",
    )
    transit_demo_parser.add_argument(
        "--gtfs-category",
        choices=["formal", "paratransit"],
        default="formal",
        help="Transit category assigned to GTFS-ingested stops/routes (default: formal).",
    )
    transit_demo_parser.add_argument(
        "--walk-graph",
        type=Path,
        default=None,
        help="Path to a walk-graph JSON file ('nodes'/'edges') enabling network impedance.",
    )
    transit_demo_parser.add_argument(
        "--demand-geojson",
        type=Path,
        required=True,
        help="Path to a GeoJSON FeatureCollection of demand nodes.",
    )
    transit_demo_parser.add_argument(
        "--corridors",
        type=Path,
        default=None,
        help="Optional path to a JSON file with 'segments' for corridor_congestion.",
    )
    transit_demo_parser.add_argument(
        "--org-id",
        type=str,
        default="nairobi-demo",
        help="org_id namespace for the demo (default: 'nairobi-demo').",
    )
    return parser


def _run_demo() -> dict[str, Any]:
    org_id = "demo-org"
    index = SpatialIndex()
    facilities = generate_synthetic_facilities(org_id, count=25, seed=42)
    index.add_facilities(facilities)

    nearest_res = tool_nearest_facilities(
        index=index,
        org_id=org_id,
        lat=41.8781,
        lon=-87.6298,
        limit=3,
    )

    demand_nodes: list[dict[str, Any]] = [
        {
            "demand_id": "dem-001",
            "org_id": org_id,
            "location": {"lat": 41.885, "lon": -87.635},
            "demand_units": 12,
            "priority": 2,
        },
        {
            "demand_id": "dem-002",
            "org_id": org_id,
            "location": {"lat": 41.862, "lon": -87.645},
            "demand_units": 18,
            "priority": 1,
        },
        {
            "demand_id": "dem-003",
            "org_id": org_id,
            "location": {"lat": 42.150, "lon": -87.950},
            "demand_units": 10,
            "priority": 3,
        },
    ]
    coverage_res = tool_coverage_gap(
        index=index,
        org_id=org_id,
        demand_nodes=demand_nodes,
        service_radius_km=5.0,
    )

    depot_id = facilities[0].facility_id
    vehicles: list[dict[str, Any]] = [
        {"vehicle_id": "veh-1", "capacity": 25},
        {"vehicle_id": "veh-2", "capacity": 25},
    ]
    dispatch_res = tool_optimize_dispatch(
        index=index,
        org_id=org_id,
        depot_facility_id=depot_id,
        vehicles=vehicles,
        stops=demand_nodes,
        time_limit_seconds=5,
    )

    return {
        "org_id": org_id,
        "facilities_indexed": len(facilities),
        "nearest_facilities": nearest_res,
        "coverage_gap": coverage_res,
        "optimize_dispatch": dispatch_res,
    }


def _run_transit_demo(args: argparse.Namespace) -> dict[str, Any]:
    """Run an end-to-end transit/mobility demo over a loaded network dataset."""
    org_id = str(args.org_id)
    transit_index = TransitIndex()
    walk_graph_index = WalkGraphIndex()

    stops_payload: list[dict[str, Any]] = []
    routes_payload: list[dict[str, Any]] = []
    skipped_notes: list[str] = []
    if args.transit_network is not None:
        network_path: Path = args.transit_network
        network_payload = json.loads(network_path.read_text(encoding="utf-8"))
        stops_payload.extend(network_payload.get("stops", []))
        routes_payload.extend(network_payload.get("routes", []))
    if args.gtfs is not None:
        gtfs_path: Path = args.gtfs
        gtfs_payload = load_transit_network_gtfs(
            gtfs_path, org_id=org_id, category=args.gtfs_category
        )
        stops_payload.extend(gtfs_payload["stops"])
        routes_payload.extend(gtfs_payload["routes"])
        skipped_notes.extend(gtfs_payload["skipped"])
    if not stops_payload:
        raise ValueError("transit-demo requires --transit-network and/or --gtfs with stops.")

    ingest_res = tool_ingest_transit_network(
        transit_index=transit_index,
        org_id=org_id,
        stops=stops_payload,
        routes=routes_payload,
    )

    demand_path: Path = args.demand_geojson
    demand_payload = json.loads(demand_path.read_text(encoding="utf-8"))
    demand_nodes = [
        n.model_dump() for n in load_demand_nodes_geojson(demand_payload, default_org_id=org_id)
    ]

    walk_graph_ingest: dict[str, Any] | None = None
    network_coverage_res: dict[str, Any] | None = None
    if args.walk_graph is not None:
        walk_graph_path: Path = args.walk_graph
        walk_payload = json.loads(walk_graph_path.read_text(encoding="utf-8"))
        walk_graph_ingest = tool_ingest_walk_graph(
            walk_graph_index=walk_graph_index,
            org_id=org_id,
            nodes=walk_payload.get("nodes", []),
            edges=walk_payload.get("edges", []),
        )
        network_coverage_res = tool_transit_coverage(
            transit_index=transit_index,
            org_id=org_id,
            demand_nodes=demand_nodes,
            walk_distance_km=0.6,
            impedance="network",
            walk_graph_index=walk_graph_index,
        )

    coverage_res = tool_transit_coverage(
        transit_index=transit_index,
        org_id=org_id,
        demand_nodes=demand_nodes,
        walk_distance_km=0.6,
    )
    interchange_res = tool_interchange_analysis(
        transit_index=transit_index,
        org_id=org_id,
        max_walk_km=0.4,
    )

    corridors_res: dict[str, Any] | None = None
    if args.corridors is not None:
        corridors_path: Path = args.corridors
        corridors_payload = json.loads(corridors_path.read_text(encoding="utf-8"))
        corridors_res = tool_corridor_congestion(
            org_id=org_id,
            segments=corridors_payload.get("segments", []),
            peak_factor=1.3,
        )

    stops_list = transit_index.list_stops(org_id)
    # optimize_siting caps candidates at 2000; stride-sample the stop list
    # deterministically so large feeds (e.g. 4k+ GTFS stops) stay in bounds.
    stride = max(1, math.ceil(len(stops_list) / 2000))
    candidates = [
        {
            "candidate_id": f"cand-{s.stop_id}",
            "org_id": org_id,
            "location": s.location.model_dump(),
            "name": f"Candidate at {s.name}",
        }
        for s in stops_list[::stride][:2000]
    ]
    siting_res = (
        tool_optimize_siting(
            org_id=org_id,
            candidates=candidates,
            demand_nodes=demand_nodes,
            k=5,
            coverage_radius_km=0.6,
        )
        if candidates
        else None
    )
    network_siting_res = (
        tool_optimize_siting(
            org_id=org_id,
            candidates=candidates,
            demand_nodes=demand_nodes,
            k=5,
            coverage_radius_km=0.6,
            impedance="network",
            walk_graph_index=walk_graph_index,
        )
        if candidates and walk_graph_ingest is not None
        else None
    )

    return {
        "org_id": org_id,
        "ingest": ingest_res,
        "gtfs_skipped": skipped_notes,
        "walk_graph_ingest": walk_graph_ingest,
        "transit_coverage": coverage_res,
        "transit_coverage_network": network_coverage_res,
        "interchange_analysis": interchange_res,
        "corridor_congestion": corridors_res,
        "optimize_siting": siting_res,
        "optimize_siting_network": network_siting_res,
    }


def _create_index_from_args(
    args: argparse.Namespace,
) -> tuple[SpatialIndex, TransitIndex, WalkGraphIndex, bool, SQLiteFacilityStore | None]:
    """Initialize indexes (with optional snapshot/SQLite store) and load startup data."""
    state_path: Path | None = getattr(args, "state_file", None)
    db_path: Path | None = getattr(args, "db_path", None)
    store = SQLiteFacilityStore(db_path) if db_path is not None else None

    if state_path is not None and state_path.exists():
        index = SpatialIndex.load_snapshot(state_path)
    else:
        index = SpatialIndex(store=store)
    transit_index = TransitIndex(store=store)
    walk_graph_index = WalkGraphIndex()

    added_facilities = False
    if args.seed_demo:
        index.add_facilities(
            generate_synthetic_facilities("demo-org", count=25, seed=42)
        )
        added_facilities = True

    if args.facilities_geojson is not None:
        geojson_path: Path = args.facilities_geojson
        payload = json.loads(geojson_path.read_text(encoding="utf-8"))
        facilities = load_facilities_geojson(payload, default_org_id=str(args.org_id))
        index.add_facilities(facilities)
        added_facilities = True

    transit_path: Path | None = getattr(args, "transit_network", None)
    if transit_path is not None:
        network_payload = json.loads(transit_path.read_text(encoding="utf-8"))
        tool_ingest_transit_network(
            transit_index=transit_index,
            org_id=str(args.org_id),
            stops=network_payload.get("stops", []),
            routes=network_payload.get("routes", []),
        )

    gtfs_path: Path | None = getattr(args, "gtfs", None)
    if gtfs_path is not None:
        gtfs_payload = load_transit_network_gtfs(gtfs_path, org_id=str(args.org_id))
        tool_ingest_transit_network(
            transit_index=transit_index,
            org_id=str(args.org_id),
            stops=gtfs_payload["stops"],
            routes=gtfs_payload["routes"],
        )

    walk_graph_path: Path | None = getattr(args, "walk_graph", None)
    if walk_graph_path is not None:
        walk_payload = json.loads(walk_graph_path.read_text(encoding="utf-8"))
        tool_ingest_walk_graph(
            walk_graph_index=walk_graph_index,
            org_id=str(args.org_id),
            nodes=walk_payload.get("nodes", []),
            edges=walk_payload.get("edges", []),
        )

    return index, transit_index, walk_graph_index, added_facilities, store


def _load_api_keys_from_env(require_auth: bool) -> dict[str, str] | None:
    """Load Bearer token -> org_id mapping from SPATIALGRID_API_KEYS env var."""
    raw = os.environ.get("SPATIALGRID_API_KEYS", "").strip()
    if not raw:
        if require_auth:
            raise ValueError(
                "SPATIALGRID_API_KEYS environment variable must be set when --require-auth is used."
            )
        return None
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
    ):
        raise ValueError("SPATIALGRID_API_KEYS must be a JSON object mapping token -> org_id.")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the SpatialGrid CLI."""
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "serve":
        index, transit_index, walk_graph_index, added_facilities, store = (
            _create_index_from_args(args)
        )
        state_path: Path | None = args.state_file
        if state_path is not None and added_facilities:
            index.save_snapshot(state_path)

        try:
            server = create_mcp_server(
                index=index,
                transit_index=transit_index,
                walk_graph_index=walk_graph_index,
                seed_demo=False,
            )
            server.run()
        finally:
            if store is not None:
                store.close()
        return 0

    if args.command == "serve-http":
        index, transit_index, walk_graph_index, _, store = _create_index_from_args(args)
        api_keys = _load_api_keys_from_env(require_auth=bool(args.require_auth))
        app = create_http_app(
            index=index,
            transit_index=transit_index,
            walk_graph_index=walk_graph_index,
            api_keys=api_keys,
            rate_limit_rpm=args.rate_limit_rpm,
            on_shutdown=store.close if store is not None else None,
        )
        uvicorn.run(app, host=str(args.host), port=int(args.port))
        return 0

    if args.command == "benchmark":
        summary = run_benchmark_suite(seed=int(args.seed))
        print(format_benchmark_markdown(summary))
        if args.json_out is not None:
            out_path: Path = args.json_out
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
        return 0

    if args.command == "demo":
        demo_summary = _run_demo()
        print(json.dumps(demo_summary, indent=2))
        return 0

    if args.command == "transit-demo":
        demo_summary = _run_transit_demo(args)
        print(json.dumps(demo_summary, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
