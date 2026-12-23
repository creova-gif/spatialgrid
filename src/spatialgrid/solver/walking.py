"""Walking-network shortest paths (multi-source Dijkstra over ingested graphs)."""

from __future__ import annotations

import heapq
import math


def network_distances(
    adjacency: dict[str, list[tuple[str, float]]],
    sources: dict[str, tuple[float, int]],
    cutoff_km: float,
) -> dict[str, tuple[float, int]]:
    """Run multi-source Dijkstra from snap points onto a walking graph.

    ``sources`` maps graph node_id -> (initial_km, tag) where ``initial_km`` is
    the off-graph access leg (snap distance) and ``tag`` is an opaque caller
    key (e.g. a stop index) carried back so callers can identify which source
    was nearest. Returns ``{node_id: (distance_km, tag)}`` for every node
    reachable within ``cutoff_km`` of some source. Ties resolve to the lowest
    tag for determinism.
    """
    best: dict[str, tuple[float, int]] = {}
    heap: list[tuple[float, int, str]] = []
    for node_id, (initial_km, tag) in sources.items():
        if initial_km > cutoff_km:
            continue
        prev = best.get(node_id)
        if prev is None or (initial_km, tag) < prev:
            best[node_id] = (initial_km, tag)
            heapq.heappush(heap, (initial_km, tag, node_id))

    while heap:
        dist, tag, node_id = heapq.heappop(heap)
        if best.get(node_id, (math.inf, -1))[0] < dist:
            continue
        for neighbor, weight in adjacency.get(node_id, []):
            next_dist = dist + weight
            if next_dist > cutoff_km:
                continue
            prev = best.get(neighbor)
            if prev is None or (next_dist, tag) < prev:
                best[neighbor] = (next_dist, tag)
                heapq.heappush(heap, (next_dist, tag, neighbor))
    return best
