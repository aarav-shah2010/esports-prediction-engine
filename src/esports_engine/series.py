"""Format-aware aggregation of independent map probabilities."""

from __future__ import annotations

from typing import Iterable


def best_of_series_probability(
    map_probabilities: Iterable[float],
    *,
    best_of: int | None = None,
) -> float:
    """Return the probability that team A wins a best-of series.

    ``map_probabilities`` must be the point-in-time probabilities for team A
    on each scheduled map, in veto/order sequence. The dynamic program stops
    contributing probability after either team reaches the required wins, so
    best-of-3 and best-of-5 formats are not approximated by averaging maps.
    """

    probabilities = tuple(float(value) for value in map_probabilities)
    if not probabilities:
        raise ValueError("at least one map probability is required")
    if any(not 0.0 <= value <= 1.0 for value in probabilities):
        raise ValueError("map probabilities must lie in [0, 1]")
    if best_of is None:
        best_of = len(probabilities)
    if best_of <= 0 or best_of % 2 == 0:
        raise ValueError("best_of must be a positive odd integer")
    wins_needed = (best_of + 1) // 2
    if len(probabilities) < best_of:
        raise ValueError("map probabilities must cover the scheduled best-of format")

    states: dict[tuple[int, int], float] = {(0, 0): 1.0}
    for probability in probabilities[:best_of]:
        updated: dict[tuple[int, int], float] = {}
        for (wins_a, wins_b), mass in states.items():
            if wins_a >= wins_needed or wins_b >= wins_needed:
                updated[(wins_a, wins_b)] = updated.get((wins_a, wins_b), 0.0) + mass
                continue
            updated[(wins_a + 1, wins_b)] = updated.get((wins_a + 1, wins_b), 0.0) + mass * probability
            updated[(wins_a, wins_b + 1)] = updated.get((wins_a, wins_b + 1), 0.0) + mass * (1.0 - probability)
        states = updated
    return float(sum(mass for (wins_a, _), mass in states.items() if wins_a >= wins_needed))
