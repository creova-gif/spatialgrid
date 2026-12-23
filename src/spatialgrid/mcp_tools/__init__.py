"""MCP server and deterministic tool exports for SpatialGrid."""

from spatialgrid.mcp_tools.server import (
    create_mcp_server,
    tool_corridor_congestion,
    tool_coverage_gap,
    tool_healthcheck,
    tool_ingest_geojson,
    tool_ingest_transit_network,
    tool_ingest_walk_graph,
    tool_interchange_analysis,
    tool_list_facilities,
    tool_list_transit_routes,
    tool_list_transit_stops,
    tool_nearest_facilities,
    tool_optimize_dispatch,
    tool_optimize_siting,
    tool_remove_facility,
    tool_transit_coverage,
)

__all__ = [
    "create_mcp_server",
    "tool_corridor_congestion",
    "tool_coverage_gap",
    "tool_healthcheck",
    "tool_ingest_geojson",
    "tool_ingest_transit_network",
    "tool_ingest_walk_graph",
    "tool_interchange_analysis",
    "tool_list_facilities",
    "tool_list_transit_routes",
    "tool_list_transit_stops",
    "tool_nearest_facilities",
    "tool_optimize_dispatch",
    "tool_optimize_siting",
    "tool_remove_facility",
    "tool_transit_coverage",
]
