"""Deterministic BPR corridor congestion model for SpatialGrid."""

from __future__ import annotations

import time
from itertools import pairwise

from spatialgrid.exceptions import TenantIsolationError
from spatialgrid.geo_utils import haversine_km
from spatialgrid.models import (
    CorridorCongestionRequest,
    CorridorCongestionResponse,
    GeoPoint,
    LevelOfService,
    SegmentCongestion,
)

_LOS_BREAKPOINTS: tuple[tuple[float, LevelOfService], ...] = (
    (0.35, "A"),
    (0.55, "B"),
    (0.75, "C"),
    (0.90, "D"),
    (1.00, "E"),
)


def level_of_service(volume_capacity_ratio: float) -> LevelOfService:
    """Map a volume/capacity ratio to an HCM-style Level of Service letter."""
    for breakpoint_, los in _LOS_BREAKPOINTS:
        if volume_capacity_ratio < breakpoint_:
            return los
    return "F"


def _polyline_length_km(path: list[GeoPoint]) -> float:
    """Compute exact geodesic length of a coordinate path in kilometers."""
    total = 0.0
    for prev, curr in pairwise(path):
        total += haversine_km(prev, curr)
    return total


def corridor_congestion(
    request: CorridorCongestionRequest,
) -> CorridorCongestionResponse:
    """Model corridor congestion via the BPR volume-delay function.

    congested travel time = free_flow_time * (1 + alpha * (v/c) ** beta)

    Defaults follow the classic U.S. BPR parameters (alpha=0.15, beta=4),
    which remain the standard macroscopic approximation used in corridors
    without sensor-derived speed curves.
    """
    start = time.perf_counter()

    for segment in request.segments:
        if segment.org_id != request.org_id:
            raise TenantIsolationError(
                f"Segment '{segment.segment_id}' org_id '{segment.org_id}' "
                f"does not match request org_id '{request.org_id}'."
            )

    results: list[SegmentCongestion] = []
    for segment in request.segments:
        effective_demand = segment.demand_vph * request.peak_factor
        vc_ratio = effective_demand / segment.capacity_vph
        speed_factor = 1.0 + request.bpr_alpha * (vc_ratio**request.bpr_beta)
        congested_speed = segment.free_flow_speed_kmh / speed_factor
        length_km = _polyline_length_km(segment.path)
        delay_min_per_km = (60.0 / congested_speed) - (60.0 / segment.free_flow_speed_kmh)

        results.append(
            SegmentCongestion(
                segment_id=segment.segment_id,
                name=segment.name,
                length_km=round(length_km, 6),
                demand_vph=segment.demand_vph,
                effective_demand_vph=round(effective_demand, 6),
                capacity_vph=segment.capacity_vph,
                volume_capacity_ratio=round(vc_ratio, 6),
                free_flow_speed_kmh=segment.free_flow_speed_kmh,
                congested_speed_kmh=round(congested_speed, 6),
                delay_min_per_km=round(max(0.0, delay_min_per_km), 6),
                level_of_service=level_of_service(vc_ratio),
            )
        )

    results.sort(key=lambda r: (-r.volume_capacity_ratio, r.segment_id))
    congested_count = sum(1 for r in results if r.volume_capacity_ratio >= 0.9)
    mean_vc = (
        sum(r.volume_capacity_ratio for r in results) / len(results) if results else 0.0
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    return CorridorCongestionResponse(
        org_id=request.org_id,
        peak_factor=request.peak_factor,
        segment_count=len(results),
        congested_segment_count=congested_count,
        mean_volume_capacity_ratio=round(mean_vc, 6),
        worst_segment_id=results[0].segment_id if results else None,
        segments=results,
        query_time_ms=elapsed_ms,
    )
