"""Geospatial utilities for H3 indexing and GeoJSON facility loading."""

from __future__ import annotations

import csv
import io
import random
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import h3
from pydantic import ValidationError

from spatialgrid.exceptions import InvalidGeometryError
from spatialgrid.models import (
    DemandNode,
    Facility,
    GeoPoint,
    TransitCategory,
    TransitRoute,
    TransitStop,
)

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

# GTFS route_type (core values) -> SpatialGrid mode label. Extended route types
# (100-1799, agency-specific) fall back to "bus".
_GTFS_ROUTE_TYPE_MODES: dict[int, str] = {
    0: "tram",
    1: "metro",
    2: "rail",
    3: "bus",
    4: "ferry",
    5: "cable_tram",
    6: "aerial_lift",
    7: "funicular",
    11: "trolleybus",
    12: "monorail",
}


def _read_gtfs_table(feed: Path, name: str, *, required: bool = True) -> list[dict[str, str]]:
    """Read one GTFS .txt table from a feed directory or .zip into row dicts."""
    if feed.is_dir():
        table_path = feed / name
        if not table_path.exists():
            if required:
                raise InvalidGeometryError(f"GTFS feed missing required file: {name}")
            return []
        with table_path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    if not zipfile.is_zipfile(feed):
        raise InvalidGeometryError(f"GTFS path is neither a directory nor a .zip: {feed}")
    with zipfile.ZipFile(feed) as archive:
        match = next(
            (n for n in archive.namelist() if n.rsplit("/", 1)[-1] == name and not n.endswith("/")),
            None,
        )
        if match is None:
            if required:
                raise InvalidGeometryError(f"GTFS zip missing required file: {name}")
            return []
        with archive.open(match) as handle:
            return list(csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig")))


def load_transit_network_gtfs(
    path: Path | str,
    org_id: str,
    category: TransitCategory = "formal",
) -> dict[str, Any]:
    """Parse a GTFS feed (directory or .zip) into an ingest_transit_network payload.

    ``stops.txt`` rows (location_type 0/1) become stops of the given
    ``category``; each ``routes.txt`` row gets a route whose stop sequence is
    the longest ``stop_times.txt`` sequence among its trips (ties broken by the
    smallest ``trip_id`` for determinism). ``shapes.txt`` supplies route
    geometry when present. ``category`` defaults to ``"formal"`` (agency GTFS)
    but should be ``"paratransit"`` for informal-network feeds like
    DigitalMatatus. Returns ``{"stops": [...], "routes": [...],
    "skipped": [...]}`` where ``skipped`` lists rejected rows.
    """
    feed = Path(path)
    stops_rows = _read_gtfs_table(feed, "stops.txt")
    routes_rows = _read_gtfs_table(feed, "routes.txt")
    trips_rows = _read_gtfs_table(feed, "trips.txt")
    stop_times_rows = _read_gtfs_table(feed, "stop_times.txt")
    shapes_rows = _read_gtfs_table(feed, "shapes.txt", required=False)

    skipped: list[str] = []

    stop_by_id: dict[str, dict[str, Any]] = {}
    for row in stops_rows:
        stop_id = (row.get("stop_id") or "").strip()
        if not stop_id:
            continue
        if stop_id in stop_by_id:
            skipped.append(f"stop '{stop_id}' skipped: duplicate stop_id")
            continue
        try:
            location_type = int((row.get("location_type") or "0").strip() or "0")
        except ValueError:
            location_type = 0
        if location_type >= 2:  # entrances/exits/generic nodes are not boarding points
            continue
        try:
            point = GeoPoint(
                lat=float(row.get("stop_lat") or ""),
                lon=float(row.get("stop_lon") or ""),
            )
        except (TypeError, ValueError):
            skipped.append(f"stop '{stop_id}' skipped: invalid stop_lat/stop_lon")
            continue
        stop_by_id[stop_id] = {
            "stop_id": stop_id,
            "org_id": org_id,
            "name": (row.get("stop_name") or "").strip() or f"GTFS stop {stop_id}",
            "location": {"lat": point.lat, "lon": point.lon},
            "category": category,
            "modes": [],
            "shelter": location_type == 1,
            "h3_index": point_to_h3(point),
            "metadata": {"source": "gtfs", "location_type": location_type},
        }

    stop_times_by_trip: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for row in stop_times_rows:
        trip_id = (row.get("trip_id") or "").strip()
        stop_id = (row.get("stop_id") or "").strip()
        try:
            seq = int((row.get("stop_sequence") or "").strip())
        except (TypeError, ValueError):
            continue
        if trip_id and stop_id:
            stop_times_by_trip[trip_id].append((seq, stop_id))

    trips_by_route: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in trips_rows:
        route_id = (row.get("route_id") or "").strip()
        if route_id and (row.get("trip_id") or "").strip():
            trips_by_route[route_id].append(row)

    shape_points: dict[str, list[GeoPoint]] = {}
    shapes_by_id: dict[str, list[tuple[int, GeoPoint]]] = defaultdict(list)
    for row in shapes_rows:
        shape_id = (row.get("shape_id") or "").strip()
        try:
            point = GeoPoint(
                lat=float(row.get("shape_pt_lat") or ""),
                lon=float(row.get("shape_pt_lon") or ""),
            )
            seq = int(float(row.get("shape_pt_sequence") or "0"))
        except (TypeError, ValueError):
            continue
        if shape_id:
            shapes_by_id[shape_id].append((seq, point))
    for shape_id, pts in shapes_by_id.items():
        shape_points[shape_id] = [p for _, p in sorted(pts)]

    routes: list[dict[str, Any]] = []
    stop_modes: dict[str, set[str]] = defaultdict(set)
    seen_route_ids: set[str] = set()
    for row in routes_rows:
        route_id = (row.get("route_id") or "").strip()
        if not route_id:
            continue
        if route_id in seen_route_ids:
            skipped.append(f"route '{route_id}' skipped: duplicate route_id")
            continue
        seen_route_ids.add(route_id)

        trips = trips_by_route.get(route_id, [])
        representative_trip = min(
            trips,
            key=lambda t: (
                -len(stop_times_by_trip.get((t.get("trip_id") or "").strip(), [])),
                (t.get("trip_id") or "").strip(),
            ),
            default=None,
        )
        sequence: list[str] = []
        if representative_trip is not None:
            trip_id = (representative_trip.get("trip_id") or "").strip()
            sequence = [
                sid
                for _, sid in sorted(stop_times_by_trip.get(trip_id, []))
                if sid in stop_by_id
            ]
        if len(sequence) < 2:
            skipped.append(f"route '{route_id}' skipped: fewer than 2 known stops")
            continue

        try:
            route_type = int((row.get("route_type") or "3").strip() or "3")
        except ValueError:
            route_type = 3
        mode = _GTFS_ROUTE_TYPE_MODES.get(route_type, "bus")
        for sid in sequence:
            stop_modes[sid].add(mode)

        directions = {
            (t.get("direction_id") or "0").strip() for t in trips
        } - {""}
        name = (
            (row.get("route_long_name") or "").strip()
            or (row.get("route_short_name") or "").strip()
            or route_id
        )
        geometry = shape_points.get((representative_trip or {}).get("shape_id") or "", [])
        routes.append(
            {
                "route_id": route_id,
                "org_id": org_id,
                "name": name,
                "category": category,
                "mode": mode,
                "stop_ids": sequence,
                "bidirectional": len(directions) > 1 or not directions,
                "geometry": [{"lat": p.lat, "lon": p.lon} for p in geometry],
                "metadata": {
                    "source": "gtfs",
                    "route_type": route_type,
                    "route_short_name": (row.get("route_short_name") or "").strip(),
                    "agency_id": (row.get("agency_id") or "").strip(),
                },
            }
        )

    for stop_id, modes in stop_modes.items():
        stop_by_id[stop_id]["modes"] = sorted(modes)

    return {"stops": list(stop_by_id.values()), "routes": routes, "skipped": skipped}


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
