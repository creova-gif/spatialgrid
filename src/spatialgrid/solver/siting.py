"""Deterministic greedy maximal-covering location solver for SpatialGrid."""

from __future__ import annotations

import time

from spatialgrid.exceptions import SpatialGridError, TenantIsolationError
from spatialgrid.geo_utils import haversine_km
from spatialgrid.index.walk_graph import WalkGraphView
from spatialgrid.models import (
    OptimizeSitingRequest,
    OptimizeSitingResponse,
    SitePick,
)
from spatialgrid.solver.walking import network_distances


def optimize_siting(
    request: OptimizeSitingRequest,
    walk_graph: WalkGraphView | None = None,
) -> OptimizeSitingResponse:
    """Select k sites greedily maximizing covered demand within the service radius.

    This is the classic Maximal Covering Location Problem (MCLP). The greedy
    pick-next-best algorithm is deterministic, runs in O(k * candidates * demand),
    and carries the standard (1 - 1/e) approximation guarantee vs. optimal.
    """
    start = time.perf_counter()

    for candidate in request.candidates:
        if candidate.org_id != request.org_id:
            raise TenantIsolationError(
                f"Candidate '{candidate.candidate_id}' org_id '{candidate.org_id}' "
                f"does not match request org_id '{request.org_id}'."
            )
    for node in request.demand_nodes:
        if node.org_id != request.org_id:
            raise TenantIsolationError(
                f"Demand node '{node.demand_id}' org_id '{node.org_id}' "
                f"does not match request org_id '{request.org_id}'."
            )

    coverage: list[list[int]] = []
    if request.impedance == "network":
        if walk_graph is None:
            raise SpatialGridError(
                "Network impedance requested but no walk graph is ingested "
                f"for org '{request.org_id}'."
            )
        demand_snaps = [
            walk_graph.snap(n.location.lat, n.location.lon, request.snap_max_km)
            for n in request.demand_nodes
        ]
        for candidate in request.candidates:
            cand_snap = walk_graph.snap(
                candidate.location.lat, candidate.location.lon, request.snap_max_km
            )
            covered_indices = []
            if cand_snap is not None:
                cand_node, cand_leg = cand_snap
                distances = network_distances(
                    walk_graph.adjacency,
                    {cand_node: (cand_leg, 0)},
                    request.coverage_radius_km,
                )
                covered_indices = [
                    idx
                    for idx, snap in enumerate(demand_snaps)
                    if snap is not None
                    and (
                        distances.get(snap[0]) is not None
                        and snap[1] + distances[snap[0]][0]
                        <= request.coverage_radius_km
                    )
                ]
            coverage.append(covered_indices)
    else:
        for candidate in request.candidates:
            covered_indices = [
                idx
                for idx, node in enumerate(request.demand_nodes)
                if haversine_km(candidate.location, node.location)
                <= request.coverage_radius_km
            ]
            coverage.append(covered_indices)

    uncovered: set[int] = set(range(len(request.demand_nodes)))
    remaining = sorted(
        range(len(request.candidates)),
        key=lambda i: request.candidates[i].candidate_id,
    )
    selected: list[SitePick] = []
    covered_units = 0

    for rank in range(1, min(request.k, len(request.candidates)) + 1):
        best_idx: int | None = None
        best_newly: list[int] = []
        best_units = -1
        for cand_idx in remaining:
            newly = [i for i in coverage[cand_idx] if i in uncovered]
            units = sum(request.demand_nodes[i].demand_units for i in newly)
            if units > best_units or (
                units == best_units
                and best_idx is not None
                and request.candidates[cand_idx].candidate_id
                < request.candidates[best_idx].candidate_id
            ):
                best_units = units
                best_idx = cand_idx
                best_newly = newly

        if best_idx is None:
            break

        candidate = request.candidates[best_idx]
        selected.append(
            SitePick(
                rank=rank,
                candidate_id=candidate.candidate_id,
                location=candidate.location,
                newly_covered_demand_units=best_units,
                newly_covered_node_ids=sorted(
                    request.demand_nodes[i].demand_id for i in best_newly
                ),
            )
        )
        uncovered.difference_update(best_newly)
        covered_units += best_units
        remaining.remove(best_idx)

    total_units = sum(node.demand_units for node in request.demand_nodes)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    return OptimizeSitingResponse(
        org_id=request.org_id,
        coverage_radius_km=request.coverage_radius_km,
        impedance=request.impedance,
        selected=selected,
        covered_demand_units=covered_units,
        total_demand_units=total_units,
        coverage_ratio=covered_units / total_units if total_units > 0 else 0.0,
        solve_time_ms=elapsed_ms,
    )
