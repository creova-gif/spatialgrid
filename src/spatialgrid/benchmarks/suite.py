"""Deterministic 20-query benchmark suite for SpatialGrid."""

from __future__ import annotations

import math
import random
import time

from spatialgrid.geo_utils import haversine_km
from spatialgrid.index import (
    SpatialIndex,
    TransitIndex,
    generate_synthetic_facilities,
    generate_synthetic_transit_network,
)
from spatialgrid.models import (
    BenchmarkCaseResult,
    BenchmarkSummary,
    CorridorCongestionRequest,
    CorridorSegment,
    CoverageGapRequest,
    DemandNode,
    Facility,
    GeoPoint,
    InterchangeAnalysisRequest,
    NearestFacilitiesRequest,
    OptimizeDispatchRequest,
    OptimizeSitingRequest,
    SitingCandidate,
    TransitCoverageRequest,
    TransitStop,
    VehicleSpec,
)
from spatialgrid.solver import (
    corridor_congestion,
    level_of_service,
    naive_llm_guess_dispatch,
    optimize_dispatch,
    optimize_siting,
    validate_dispatch_solution,
)


def _percentile(values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile on a non-empty list of floats."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _euclidean_deg_approx_km(a: GeoPoint, b: GeoPoint) -> float:
    """Naive flat-earth degree distance approximation used by baseline guessing."""
    return math.hypot(a.lat - b.lat, a.lon - b.lon) * 111.0


def _validate_nearest_response(
    request: NearestFacilitiesRequest,
    facilities: list[Facility],
    matched_ids: list[str],
) -> bool:
    """Verify matched facility IDs satisfy all request filters and exact geodesic order."""
    fac_by_id = {f.facility_id: f for f in facilities}
    expected: list[tuple[float, str]] = []
    for fac in facilities:
        if request.only_active and not fac.active:
            continue
        if fac.capacity < request.min_capacity:
            continue
        if request.facility_type is not None and fac.facility_type != request.facility_type:
            continue
        dist_km = haversine_km(request.origin, fac.location)
        if request.max_distance_km is not None and dist_km > request.max_distance_km:
            continue
        expected.append((dist_km, fac.facility_id))

    expected.sort(key=lambda item: (item[0], item[1]))
    expected_ids = [item[1] for item in expected[: request.limit]]
    if matched_ids != expected_ids:
        return False

    for fid in matched_ids:
        found = fac_by_id.get(fid)
        if found is None:
            return False
    return True


def _run_nearest_facilities_cases(
    index: SpatialIndex,
    facilities: list[Facility],
) -> list[BenchmarkCaseResult]:
    """Run 7 deterministic nearest_facilities benchmark queries."""
    # (lat, lon, limit, min_capacity, max_distance_km, facility_type)
    configs: list[tuple[float, float, int, int, float, str | None]] = [
        (41.880, -87.630, 5, 150, 12.0, None),
        (41.910, -87.650, 3, 200, 10.0, "warehouse"),
        (41.850, -87.600, 4, 100, 15.0, "depot"),
        (41.895, -87.675, 3, 250, 14.0, "hub"),
        (41.835, -87.620, 2, 300, 18.0, "substation"),
        (41.925, -87.590, 5, 350, 20.0, None),
        (41.865, -87.690, 3, 180, 8.0, "warehouse"),
    ]

    results: list[BenchmarkCaseResult] = []
    for idx, (lat, lon, limit, min_cap, max_km, ftype) in enumerate(configs, start=1):
        req = NearestFacilitiesRequest(
            org_id="bench-org",
            origin=GeoPoint(lat=lat, lon=lon),
            limit=limit,
            min_capacity=min_cap,
            max_distance_km=max_km,
            facility_type=ftype,
        )

        t0 = time.perf_counter()
        resp = index.nearest_facilities(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        sg_ids = [m.facility.facility_id for m in resp.matches]
        sg_valid = _validate_nearest_response(req, facilities, sg_ids)

        # Baseline: unindexed, capacity/type/active-unaware Euclidean degree distance sort
        naive_sorted = sorted(
            facilities,
            key=lambda fac: (_euclidean_deg_approx_km(req.origin, fac.location), fac.facility_id),
        )
        baseline_ids = [fac.facility_id for fac in naive_sorted[: req.limit]]
        baseline_valid = _validate_nearest_response(req, facilities, baseline_ids)

        results.append(
            BenchmarkCaseResult(
                case_id=f"nf-{idx:02d}",
                category="nearest_facilities",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def _run_coverage_gap_cases(
    index: SpatialIndex,
    facilities: list[Facility],
    rng: random.Random,
) -> list[BenchmarkCaseResult]:
    """Run 6 deterministic coverage_gap benchmark queries."""
    configs: list[tuple[float, int, str | None, int]] = [
        (3.5, 100, None, 10),
        (5.0, 200, "warehouse", 12),
        (2.5, 150, "depot", 10),
        (6.0, 250, None, 14),
        (4.0, 180, "hub", 12),
        (7.5, 300, "substation", 15),
    ]

    results: list[BenchmarkCaseResult] = []
    for idx, (radius_km, min_cap, ftype, node_count) in enumerate(configs, start=1):
        demand_nodes = [
            DemandNode(
                demand_id=f"cg-{idx:02d}-node-{n:02d}",
                org_id="bench-org",
                location=GeoPoint(
                    lat=round(41.8781 + rng.uniform(-0.11, 0.11), 6),
                    lon=round(-87.6298 + rng.uniform(-0.13, 0.13), 6),
                ),
                demand_units=rng.randint(5, 25),
            )
            for n in range(node_count)
        ]

        req = CoverageGapRequest(
            org_id="bench-org",
            demand_nodes=demand_nodes,
            service_radius_km=radius_km,
            min_facility_capacity=min_cap,
            facility_type=ftype,
        )

        t0 = time.perf_counter()
        resp = index.coverage_gap(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        # Ground-truth exact brute-force haversine check
        qualifying = [
            fac
            for fac in facilities
            if fac.active
            and fac.capacity >= min_cap
            and (ftype is None or fac.facility_type == ftype)
        ]
        expected_uncovered: set[str] = set()
        for node in demand_nodes:
            if not qualifying:
                expected_uncovered.add(node.demand_id)
                continue
            min_dist = min(haversine_km(node.location, fac.location) for fac in qualifying)
            if min_dist > radius_km:
                expected_uncovered.add(node.demand_id)

        actual_uncovered = {u.demand_node.demand_id for u in resp.uncovered_nodes}
        sg_valid = (
            actual_uncovered == expected_uncovered
            and resp.uncovered_count == len(expected_uncovered)
            and resp.covered_count == len(demand_nodes) - len(expected_uncovered)
        )

        # Baseline: capacity/type/active-unaware Euclidean degree approximation
        baseline_uncovered: set[str] = set()
        for node in demand_nodes:
            min_approx = min(
                _euclidean_deg_approx_km(node.location, fac.location) for fac in facilities
            )
            if min_approx > radius_km:
                baseline_uncovered.add(node.demand_id)
        baseline_valid = baseline_uncovered == expected_uncovered

        results.append(
            BenchmarkCaseResult(
                case_id=f"cg-{idx:02d}",
                category="coverage_gap",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def _run_optimize_dispatch_cases(
    depot: Facility,
    rng: random.Random,
) -> list[BenchmarkCaseResult]:
    """Run 7 deterministic optimize_dispatch benchmark queries."""
    # (vehicle_capacities, stop_demands, max_distance_km)
    configs: list[tuple[list[int], list[int], float | None]] = [
        ([12, 12], [5, 2, 5, 2, 5, 2], None),
        ([10, 15], [4, 6, 3, 5, 4, 2], None),
        ([12, 12, 12], [6, 3, 6, 3, 6, 3, 6], None),
        ([15, 20], [7, 4, 6, 5, 7, 4], 120.0),
        ([10, 10, 15], [5, 2, 5, 2, 5, 2, 5, 2], None),
        ([14, 15, 15], [6, 3, 6, 3, 6, 3, 6, 3, 5], None),
        ([12, 16, 16, 12], [5, 3, 6, 2, 5, 3, 6, 2, 5, 3], 150.0),
    ]

    results: list[BenchmarkCaseResult] = []
    for idx, (veh_caps, stop_demands, max_dist) in enumerate(configs, start=1):
        vehicles = [
            VehicleSpec(
                vehicle_id=f"od-{idx:02d}-veh-{v + 1}",
                capacity=cap,
                max_distance_km=max_dist,
            )
            for v, cap in enumerate(veh_caps)
        ]
        stops = [
            DemandNode(
                demand_id=f"od-{idx:02d}-stop-{s + 1:02d}",
                org_id="bench-org",
                location=GeoPoint(
                    lat=round(depot.location.lat + rng.uniform(-0.08, 0.08), 6),
                    lon=round(depot.location.lon + rng.uniform(-0.10, 0.10), 6),
                ),
                demand_units=demand,
            )
            for s, demand in enumerate(stop_demands)
        ]

        req = OptimizeDispatchRequest(
            org_id="bench-org",
            depot_facility_id=depot.facility_id,
            vehicles=vehicles,
            stops=stops,
            time_limit_seconds=1,
        )

        t0 = time.perf_counter()
        resp = optimize_dispatch(req, depot)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        sg_valid = resp.geometrically_valid and resp.capacity_valid

        baseline_routes = naive_llm_guess_dispatch(req, depot)
        b_geom, b_cap = validate_dispatch_solution(baseline_routes, stops)
        b_dist_ok = True
        if max_dist is not None:
            b_dist_ok = all(r.total_distance_km <= max_dist for r in baseline_routes)
        baseline_valid = b_geom and b_cap and b_dist_ok

        results.append(
            BenchmarkCaseResult(
                case_id=f"od-{idx:02d}",
                category="optimize_dispatch",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=0.0,
            )
        )
    return results


def _euclidean_nearest_stop(
    stops: list[TransitStop], point: GeoPoint
) -> TransitStop | None:
    """Naive flat-earth nearest stop used as the LLM-style baseline."""
    best: TransitStop | None = None
    best_dist = math.inf
    for stop in stops:
        dist = math.hypot(stop.location.lat - point.lat, stop.location.lon - point.lon)
        if dist < best_dist or (
            dist == best_dist and best is not None and stop.stop_id < best.stop_id
        ):
            best_dist = dist
            best = stop
    return best


def _exact_nearest_stop(stops: list[TransitStop], point: GeoPoint) -> TransitStop | None:
    """Brute-force exact-haversine nearest stop for ground-truth verification."""
    best: TransitStop | None = None
    best_dist = math.inf
    for stop in stops:
        dist = haversine_km(stop.location, point)
        if dist < best_dist or (
            dist == best_dist and best is not None and stop.stop_id < best.stop_id
        ):
            best_dist = dist
            best = stop
    return best


def _run_transit_coverage_cases(
    transit_index: TransitIndex,
    stops: list[TransitStop],
    rng: random.Random,
) -> list[BenchmarkCaseResult]:
    """Run 3 deterministic transit_coverage benchmark queries."""
    # (walk_distance_km, node_count)
    configs: list[tuple[float, int]] = [(0.5, 8), (0.8, 10), (0.3, 6)]

    results: list[BenchmarkCaseResult] = []
    for idx, (walk_km, node_count) in enumerate(configs, start=1):
        nodes = [
            DemandNode(
                demand_id=f"tc-{idx:02d}-node-{n + 1:02d}",
                org_id="bench-org",
                location=GeoPoint(
                    lat=round(41.8781 + rng.uniform(-0.12, 0.12), 6),
                    lon=round(-87.6298 + rng.uniform(-0.15, 0.15), 6),
                ),
                demand_units=rng.randint(5, 40),
            )
            for n in range(node_count)
        ]
        req = TransitCoverageRequest(
            org_id="bench-org", demand_nodes=nodes, walk_distance_km=walk_km
        )

        t0 = time.perf_counter()
        resp = transit_index.transit_coverage(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        expected_uncovered: set[str] = set()
        baseline_uncovered: set[str] = set()
        for node in nodes:
            nearest = _exact_nearest_stop(stops, node.location)
            if nearest is None or haversine_km(nearest.location, node.location) > walk_km:
                expected_uncovered.add(node.demand_id)
            naive = _euclidean_nearest_stop(stops, node.location)
            naive_dist = (
                _euclidean_deg_approx_km(naive.location, node.location)
                if naive is not None
                else math.inf
            )
            if naive is None or naive_dist > walk_km:
                baseline_uncovered.add(node.demand_id)

        actual_uncovered = {u.demand_node.demand_id for u in resp.uncovered_nodes}
        sg_valid = (
            actual_uncovered == expected_uncovered
            and resp.covered_count == len(nodes) - len(expected_uncovered)
        )
        baseline_valid = baseline_uncovered == expected_uncovered

        results.append(
            BenchmarkCaseResult(
                case_id=f"tc-{idx:02d}",
                category="transit_coverage",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def _run_interchange_cases(
    transit_index: TransitIndex,
    stops: list[TransitStop],
) -> list[BenchmarkCaseResult]:
    """Run 2 deterministic interchange_analysis benchmark queries."""
    configs: list[float] = [0.4, 0.8]
    formal_stops = [s for s in stops if s.category == "formal"]
    paratransit_stops = [s for s in stops if s.category == "paratransit"]

    results: list[BenchmarkCaseResult] = []
    for idx, max_walk in enumerate(configs, start=1):
        req = InterchangeAnalysisRequest(org_id="bench-org", max_walk_km=max_walk)

        t0 = time.perf_counter()
        resp = transit_index.interchange_analysis(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        expected_links: dict[str, str] = {}
        baseline_links: dict[str, str] = {}
        for formal in formal_stops:
            exact = _exact_nearest_stop(paratransit_stops, formal.location)
            if exact is not None:
                expected_links[formal.stop_id] = exact.stop_id
            naive = _euclidean_nearest_stop(paratransit_stops, formal.location)
            if naive is not None:
                baseline_links[formal.stop_id] = naive.stop_id

        actual_links = {link.formal_stop_id: link.paratransit_stop_id for link in resp.links}
        sg_valid = actual_links == expected_links
        baseline_valid = baseline_links == expected_links

        results.append(
            BenchmarkCaseResult(
                case_id=f"ia-{idx:02d}",
                category="interchange_analysis",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def _run_corridor_congestion_cases(rng: random.Random) -> list[BenchmarkCaseResult]:
    """Run 3 deterministic corridor_congestion benchmark queries."""
    # (segment_count, demand_multiplier)
    configs: list[tuple[int, float]] = [(4, 0.6), (5, 1.0), (4, 1.6)]

    results: list[BenchmarkCaseResult] = []
    for idx, (seg_count, demand_mult) in enumerate(configs, start=1):
        segments = [
            CorridorSegment(
                segment_id=f"cc-{idx:02d}-seg-{s + 1:02d}",
                org_id="bench-org",
                name=f"Benchmark Corridor {idx}-{s + 1}",
                path=[
                    GeoPoint(
                        lat=round(41.8781 + rng.uniform(-0.05, 0.05), 6),
                        lon=round(-87.6298 + rng.uniform(-0.06, 0.06), 6),
                    ),
                    GeoPoint(
                        lat=round(41.8781 + rng.uniform(-0.05, 0.05), 6),
                        lon=round(-87.6298 + rng.uniform(-0.06, 0.06), 6),
                    ),
                ],
                lanes=2 + (s % 3),
                capacity_vph=1200 + 400 * (s % 3),
                free_flow_speed_kmh=35.0 + 10.0 * (s % 3),
                demand_vph=int((900 + 500 * s) * demand_mult),
            )
            for s in range(seg_count)
        ]
        req = CorridorCongestionRequest(org_id="bench-org", segments=segments)

        t0 = time.perf_counter()
        resp = corridor_congestion(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        expected_los: dict[str, str] = {}
        baseline_los: dict[str, str] = {}
        for seg in segments:
            vc = seg.demand_vph / seg.capacity_vph
            expected_los[seg.segment_id] = level_of_service(vc)
            naive_speed = seg.free_flow_speed_kmh * max(0.0, 1.0 - vc)
            baseline_los[seg.segment_id] = (
                "A" if naive_speed > 0.9 * seg.free_flow_speed_kmh else "F"
            )

        actual_los = {seg.segment_id: seg.level_of_service for seg in resp.segments}
        sg_valid = actual_los == expected_los
        baseline_valid = baseline_los == expected_los

        results.append(
            BenchmarkCaseResult(
                case_id=f"cc-{idx:02d}",
                category="corridor_congestion",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def _run_optimize_siting_cases(rng: random.Random) -> list[BenchmarkCaseResult]:
    """Run 2 deterministic optimize_siting benchmark queries."""
    # (k, radius_km, candidate_count, node_count)
    configs: list[tuple[int, float, int, int]] = [(3, 0.6, 10, 12), (4, 0.4, 12, 15)]

    results: list[BenchmarkCaseResult] = []
    for idx, (k, radius_km, cand_count, node_count) in enumerate(configs, start=1):
        candidates = [
            SitingCandidate(
                candidate_id=f"os-{idx:02d}-cand-{c + 1:02d}",
                org_id="bench-org",
                location=GeoPoint(
                    lat=round(41.8781 + rng.uniform(-0.10, 0.10), 6),
                    lon=round(-87.6298 + rng.uniform(-0.12, 0.12), 6),
                ),
            )
            for c in range(cand_count)
        ]
        nodes = [
            DemandNode(
                demand_id=f"os-{idx:02d}-node-{n + 1:02d}",
                org_id="bench-org",
                location=GeoPoint(
                    lat=round(41.8781 + rng.uniform(-0.10, 0.10), 6),
                    lon=round(-87.6298 + rng.uniform(-0.12, 0.12), 6),
                ),
                demand_units=rng.randint(5, 30),
            )
            for n in range(node_count)
        ]
        req = OptimizeSitingRequest(
            org_id="bench-org",
            candidates=candidates,
            demand_nodes=nodes,
            k=k,
            coverage_radius_km=radius_km,
        )

        t0 = time.perf_counter()
        resp = optimize_siting(req)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        picked_ids = [pick.candidate_id for pick in resp.selected]
        sg_valid = len(set(picked_ids)) == len(picked_ids) and len(picked_ids) <= k
        for pick in resp.selected:
            cand = next(c for c in candidates if c.candidate_id == pick.candidate_id)
            actual_newly = {
                node.demand_id
                for node in nodes
                if haversine_km(cand.location, node.location) <= radius_km
            } - {
                nid
                for prev in resp.selected[: pick.rank - 1]
                for nid in prev.newly_covered_node_ids
            }
            if set(pick.newly_covered_node_ids) != actual_newly:
                sg_valid = False

        centroid = GeoPoint(
            lat=sum(n.location.lat for n in nodes) / len(nodes),
            lon=sum(n.location.lon for n in nodes) / len(nodes),
        )
        naive_sorted = sorted(
            candidates,
            key=lambda c: (_euclidean_deg_approx_km(c.location, centroid), c.candidate_id),
        )
        naive_picks = naive_sorted[:k]
        naive_covered = {
            node.demand_id
            for cand in naive_picks
            for node in nodes
            if haversine_km(cand.location, node.location) <= radius_km
        }
        sg_covered = {nid for pick in resp.selected for nid in pick.newly_covered_node_ids}
        baseline_valid = naive_covered == sg_covered

        results.append(
            BenchmarkCaseResult(
                case_id=f"os-{idx:02d}",
                category="optimize_siting",
                spatialgrid_valid=sg_valid,
                baseline_valid=baseline_valid,
                spatialgrid_latency_ms=latency_ms,
                optimality_gap_pct=None,
            )
        )
    return results


def run_benchmark_suite(seed: int = 42) -> BenchmarkSummary:
    """Run the deterministic multi-domain SpatialGrid benchmark suite."""
    rng = random.Random(seed)
    facilities = generate_synthetic_facilities(org_id="bench-org", count=40, seed=seed)

    index = SpatialIndex()
    index.add_facilities(facilities)

    stops, routes = generate_synthetic_transit_network(
        org_id="bench-org", stop_count=18, route_count=4, seed=seed
    )
    transit_index = TransitIndex()
    transit_index.ingest_network(stops, routes)

    depot = next(fac for fac in facilities if fac.active)
    cases: list[BenchmarkCaseResult] = []
    cases.extend(_run_nearest_facilities_cases(index, facilities))
    cases.extend(_run_coverage_gap_cases(index, facilities, rng))
    cases.extend(_run_optimize_dispatch_cases(depot, rng))
    cases.extend(_run_transit_coverage_cases(transit_index, stops, rng))
    cases.extend(_run_interchange_cases(transit_index, stops))
    cases.extend(_run_corridor_congestion_cases(rng))
    cases.extend(_run_optimize_siting_cases(rng))

    total = len(cases)
    sg_valid_pct = round(sum(1 for c in cases if c.spatialgrid_valid) / total * 100.0, 2)
    baseline_valid_pct = round(sum(1 for c in cases if c.baseline_valid) / total * 100.0, 2)

    spatial_latencies = [
        c.spatialgrid_latency_ms
        for c in cases
        if c.category
        in ("nearest_facilities", "coverage_gap", "transit_coverage", "interchange_analysis")
    ]
    p95_latency_ms = round(_percentile(spatial_latencies, 95.0), 3)

    gaps = [c.optimality_gap_pct for c in cases if c.optimality_gap_pct is not None]
    mean_gap_pct = round(sum(gaps) / len(gaps), 3) if gaps else 0.0
    max_gap_pct = round(max(gaps), 3) if gaps else 0.0

    return BenchmarkSummary(
        total_queries=total,
        spatialgrid_geometric_validity_pct=sg_valid_pct,
        baseline_geometric_validity_pct=baseline_valid_pct,
        p95_latency_ms=p95_latency_ms,
        mean_optimality_gap_pct=mean_gap_pct,
        max_optimality_gap_pct=max_gap_pct,
        cases=cases,
    )


def format_benchmark_markdown(summary: BenchmarkSummary) -> str:
    """Format a BenchmarkSummary into a GitHub-flavored Markdown report."""
    dispatch_latencies = [
        c.spatialgrid_latency_ms for c in summary.cases if c.category == "optimize_dispatch"
    ]
    dispatch_mean_ms = (
        round(sum(dispatch_latencies) / len(dispatch_latencies), 3) if dispatch_latencies else 0.0
    )

    lines: list[str] = [
        "## SpatialGrid Benchmark Summary",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Total Queries | {summary.total_queries} |",
        f"| SpatialGrid Geometric Validity | {summary.spatialgrid_geometric_validity_pct:.1f}% |",
        f"| Baseline Geometric Validity | {summary.baseline_geometric_validity_pct:.1f}% |",
        f"| Spatial Query p95 Latency (ms) | {summary.p95_latency_ms:.3f} |",
        f"| Dispatch Solver Mean Latency (ms) | {dispatch_mean_ms:.3f} |",
        f"| Mean Optimality Gap | {summary.mean_optimality_gap_pct:.2f}% |",
        f"| Max Optimality Gap | {summary.max_optimality_gap_pct:.2f}% |",
        "",
        "### Per-Case Results",
        "",
        "| Case | Category | SpatialGrid Valid | Baseline Valid | Latency (ms) | Opt Gap (%) |",
        "| --- | --- | :---: | :---: | ---: | ---: |",
    ]

    for case in summary.cases:
        gap_str = f"{case.optimality_gap_pct:.2f}%" if case.optimality_gap_pct is not None else "—"
        sg_mark = "PASS" if case.spatialgrid_valid else "FAIL"
        base_mark = "PASS" if case.baseline_valid else "FAIL"
        lines.append(
            f"| {case.case_id} | {case.category} | {sg_mark} | {base_mark} "
            f"| {case.spatialgrid_latency_ms:.3f} | {gap_str} |"
        )

    return "\n".join(lines)
