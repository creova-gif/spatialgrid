"""Geospatial utilities for H3 indexing and GeoJSON facility loading."""

from __future__ import annotations

import random
from typing import Any

import h3
from pydantic import ValidationError

from spatialgrid.exceptions import InvalidGeometryError
from spatialgrid.models import DemandNode, Facility, GeoPoint, TransitRoute, TransitStop

DEFAULT_H3_RESOLUTION = 7
_DEFAULT_CENTER = GeoPoint(lat=41.8781, lon=-87.6298)
_SYNTHETIC_TYPES = ("warehouse", "depot", "hub", "substation")


def point_to_h3(point: GeoPoint, resolution: int = DEFAULT_H3_RESOLUTION) -> str:
    """Convert a WGS84 GeoPoint to an H3 cell ID at the given resolution."""
    return str(h3.latlng_to_cell(point.lat, point.lon, resolution))


def h3_grid_distance(cell_a: str, cell_b: str) -> int | None:
    """Return H3 grid ring distance between two cells, or None if invalid or too far apart."""
    try:
        return int(h3.grid_distance(cell_a, cell_b))
    except (h3.H3BaseException, ValueError):
        return None


def h3_grid_disk(cell: str, k: int = 1) -> set[str]:
    """Return the set of H3 cell IDs within k grid steps of cell (inclusive)."""
    if k < 0:
        raise InvalidGeometryError(f"H3 grid disk radius k must be non-negative, got {k}.")
    try:
        return {str(c) for c in h3.grid_disk(cell, k)}
    except (h3.H3BaseException, ValueError, TypeError) as exc:
        raise InvalidGeometryError(f"Invalid H3 cell '{cell}' for grid_disk: {exc}") from exc


def _parse_point_coordinates(geometry: Any, index: int) -> GeoPoint:
    """Validate and convert a GeoJSON Point geometry into a GeoPoint."""
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise InvalidGeometryError(f"Feature at index {index} must have a Point geometry.")

    coords = geometry.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) < 2:
        raise InvalidGeometryError(
            f"Feature at index {index} Point coordinates must be [lon, lat]."
        )

    lon_raw, lat_raw = coords[0], coords[1]
    if isinstance(lon_raw, bool) or isinstance(lat_raw, bool):
        raise InvalidGeometryError(f"Feature at index {index} has boolean coordinates.")
    if not isinstance(lon_raw, (int, float)) or not isinstance(lat_raw, (int, float)):
        raise InvalidGeometryError(f"Feature at index {index} has non-numeric coordinates.")

    try:
        return GeoPoint(lat=float(lat_raw), lon=float(lon_raw))
    except ValidationError as exc:
        raise InvalidGeometryError(
            f"Feature at index {index} has out-of-range coordinates."
        ) from exc


def load_facilities_geojson(payload: dict[str, Any], default_org_id: str) -> list[Facility]:
    """Parse a GeoJSON FeatureCollection of Point features into Facility models."""
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise InvalidGeometryError("GeoJSON payload must be a FeatureCollection.")

    features = payload.get("features")
    if not isinstance(features, list):
        raise InvalidGeometryError("GeoJSON FeatureCollection must contain a 'features' list.")

    facilities: list[Facility] = []
    for idx, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise InvalidGeometryError(f"Item at index {idx} must be a GeoJSON Feature.")

        location = _parse_point_coordinates(feature.get("geometry"), idx)

        raw_props = feature.get("properties")
        if raw_props is None:
            props: dict[str, Any] = {}
        elif isinstance(raw_props, dict):
            props = raw_props
        else:
            raise InvalidGeometryError(f"Feature at index {idx} properties must be a mapping.")

        raw_id = feature.get("id") if feature.get("id") is not None else props.get("facility_id")
        if raw_id is None or not str(raw_id).strip():
            raise InvalidGeometryError(
                f"Feature at index {idx} must define 'id' or 'properties.facility_id'."
            )
        facility_id = str(raw_id)

        raw_name = props.get("name")
        name = str(raw_name) if raw_name is not None and str(raw_name).strip() else facility_id

        raw_org = props.get("org_id")
        org_id = str(raw_org) if raw_org is not None and str(raw_org).strip() else default_org_id

        raw_metadata = props.get("metadata")
        metadata = dict(raw_metadata) if isinstance(raw_metadata, dict) else {}

        try:
            facility = Facility(
                facility_id=facility_id,
                org_id=org_id,
                name=name,
                location=location,
                capacity=props.get("capacity", 0),
                facility_type=props.get("facility_type", "warehouse"),
                active=props.get("active", True),
                h3_index=point_to_h3(location),
                metadata=metadata,
            )
        except (ValidationError, TypeError, ValueError) as exc:
            raise InvalidGeometryError(
                f"Feature at index {idx} has invalid facility attributes: {exc}"
            ) from exc

        facilities.append(facility)

    return facilities


def load_demand_nodes_geojson(payload: dict[str, Any], default_org_id: str) -> list[DemandNode]:
    """Parse a GeoJSON FeatureCollection of Point features into DemandNode models."""
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise InvalidGeometryError("GeoJSON payload must be a FeatureCollection.")

    features = payload.get("features")
    if not isinstance(features, list):
        raise InvalidGeometryError("GeoJSON FeatureCollection must contain a 'features' list.")

    nodes: list[DemandNode] = []
    for idx, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise InvalidGeometryError(f"Item at index {idx} must be a GeoJSON Feature.")

        location = _parse_point_coordinates(feature.get("geometry"), idx)

        raw_props = feature.get("properties")
        if raw_props is None:
            props: dict[str, Any] = {}
        elif isinstance(raw_props, dict):
            props = raw_props
        else:
            raise InvalidGeometryError(f"Feature at index {idx} properties must be a mapping.")

        raw_id = feature.get("id") if feature.get("id") is not None else props.get("demand_id")
        if raw_id is None or not str(raw_id).strip():
            raise InvalidGeometryError(
                f"Feature at index {idx} must define 'id' or 'properties.demand_id'."
            )
        demand_id = str(raw_id)

        raw_org = props.get("org_id")
        org_id = str(raw_org) if raw_org is not None and str(raw_org).strip() else default_org_id

        raw_metadata = props.get("metadata")
        metadata = dict(raw_metadata) if isinstance(raw_metadata, dict) else {}
        raw_name = props.get("name")
        if raw_name is not None:
            metadata.setdefault("name", str(raw_name))

        try:
            nodes.append(
                DemandNode(
                    demand_id=demand_id,
                    org_id=org_id,
                    location=location,
                    demand_units=int(props.get("demand_units", 0)),
                    priority=int(props.get("priority", 1)),
                    metadata=metadata,
                )
            )
        except (ValidationError, TypeError, ValueError) as exc:
            raise InvalidGeometryError(
                f"Feature at index {idx} has invalid demand node attributes: {exc}"
            ) from exc

    return nodes


def generate_synthetic_facilities(
    org_id: str,
    count: int = 25,
    seed: int = 42,
    center: GeoPoint | None = None,
) -> list[Facility]:
    """Generate a deterministic synthetic urban facility dataset around a center point."""
    if count < 0:
        raise ValueError("count must be non-negative.")

    origin = center or _DEFAULT_CENTER
    rng = random.Random(seed)
    facilities: list[Facility] = []

    for i in range(count):
        dlat = rng.uniform(-0.10, 0.10)
        dlon = rng.uniform(-0.12, 0.12)
        lat = max(-90.0, min(90.0, origin.lat + dlat))
        lon = max(-180.0, min(180.0, origin.lon + dlon))
        location = GeoPoint(lat=round(lat, 6), lon=round(lon, 6))
        facility_type = _SYNTHETIC_TYPES[i % len(_SYNTHETIC_TYPES)]
        capacity = rng.randint(50, 500)
        active = (i % 10) != 9

        facilities.append(
            Facility(
                facility_id=f"{org_id}-fac-{i:03d}",
                org_id=org_id,
                name=f"Synthetic {facility_type.title()} {i:03d}",
                location=location,
                capacity=capacity,
                facility_type=facility_type,
                active=active,
                h3_index=point_to_h3(location),
                metadata={"synthetic": True, "seed": seed},
            )
        )

    return facilities


_PARATRANSIT_MODES = ("matatu", "minibus", "boda")
_FORMAL_MODES = ("brt", "rail")


def generate_synthetic_transit_network(
    org_id: str,
    stop_count: int = 18,
    route_count: int = 4,
    seed: int = 42,
    center: GeoPoint | None = None,
) -> tuple[list[TransitStop], list[TransitRoute]]:
    """Generate a deterministic synthetic mixed formal/paratransit network.

    Roughly every third stop is formal (BRT/rail); the remainder are paratransit
    stages. Routes chain stops in index order so corridors are geographically
    coherent within the synthetic cluster.
    """
    if stop_count < route_count * 2:
        raise ValueError("stop_count must be >= 2 * route_count.")

    origin = center or _DEFAULT_CENTER
    rng = random.Random(seed)

    stops: list[TransitStop] = []
    for i in range(stop_count):
        dlat = rng.uniform(-0.12, 0.12)
        dlon = rng.uniform(-0.15, 0.15)
        location = GeoPoint(
            lat=round(max(-90.0, min(90.0, origin.lat + dlat)), 6),
            lon=round(max(-180.0, min(180.0, origin.lon + dlon)), 6),
        )
        formal = (i % 3) == 0
        stops.append(
            TransitStop(
                stop_id=f"{org_id}-stop-{i:03d}",
                org_id=org_id,
                name=f"Synthetic Stop {i:03d}",
                location=location,
                category="formal" if formal else "paratransit",
                modes=[_FORMAL_MODES[i % len(_FORMAL_MODES)]]
                if formal
                else [_PARATRANSIT_MODES[i % len(_PARATRANSIT_MODES)]],
                shelter=formal,
                h3_index=point_to_h3(location),
                metadata={"synthetic": True, "seed": seed},
            )
        )

    routes: list[TransitRoute] = []
    window = max(2, stop_count // route_count)
    for r in range(route_count):
        start = r * window
        route_stops = stops[start : start + window]
        formal = (r % 3) == 0
        routes.append(
            TransitRoute(
                route_id=f"{org_id}-route-{r:02d}",
                org_id=org_id,
                name=f"Synthetic Route {r:02d}",
                category="formal" if formal else "paratransit",
                mode=_FORMAL_MODES[r % len(_FORMAL_MODES)]
                if formal
                else _PARATRANSIT_MODES[r % len(_PARATRANSIT_MODES)],
                stop_ids=[s.stop_id for s in route_stops],
                headway_minutes=5.0 if formal else float(2 + (r % 4)),
                metadata={"synthetic": True, "seed": seed},
            )
        )

    return stops, routes
