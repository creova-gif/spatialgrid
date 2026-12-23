"""OR-Tools CVRP solver and heuristic baselines for SpatialGrid."""

from spatialgrid.solver.baseline import (
    naive_llm_guess_dispatch,
    nearest_neighbor_heuristic,
)
from spatialgrid.solver.dispatch import (
    optimize_dispatch,
    routes_to_geojson,
    validate_dispatch_solution,
)
from spatialgrid.solver.siting import optimize_siting
from spatialgrid.solver.traffic import corridor_congestion, level_of_service

__all__ = [
    "corridor_congestion",
    "level_of_service",
    "naive_llm_guess_dispatch",
    "nearest_neighbor_heuristic",
    "optimize_dispatch",
    "optimize_siting",
    "routes_to_geojson",
    "validate_dispatch_solution",
]
