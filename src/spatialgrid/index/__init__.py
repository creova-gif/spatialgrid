"""Spatial indexing package combining H3 hierarchical grids and Shapely STRtree."""

from spatialgrid.index.geo import (
    DEFAULT_H3_RESOLUTION,
    generate_synthetic_facilities,
    generate_synthetic_transit_network,
    h3_grid_disk,
    h3_grid_distance,
    load_demand_nodes_geojson,
    load_facilities_geojson,
    load_transit_network_gtfs,
    point_to_h3,
)
from spatialgrid.index.spatial_index import SpatialIndex
from spatialgrid.index.transit_index import TransitIndex

__all__ = [
    "DEFAULT_H3_RESOLUTION",
    "SpatialIndex",
    "TransitIndex",
    "generate_synthetic_facilities",
    "generate_synthetic_transit_network",
    "h3_grid_disk",
    "h3_grid_distance",
    "load_demand_nodes_geojson",
    "load_facilities_geojson",
    "load_transit_network_gtfs",
    "point_to_h3",
]
