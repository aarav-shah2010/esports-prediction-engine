"""Data-readiness gates for deciding whether a title enters modeling."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DataReadinessAssessment:
    title: str
    historical_maps: int
    historical_series: int
    stable_entity_ids: bool
    reliable_timestamps: bool
    roster_history: bool
    patch_version_history: bool
    matching_market_count: int
    minimum_maps: int = 10_000
    minimum_series: int = 3_000
    minimum_matching_markets: int = 100

    @property
    def structured_history(self) -> bool:
        return self.historical_maps >= self.minimum_maps or self.historical_series >= self.minimum_series

    @property
    def matching_markets(self) -> bool:
        return self.matching_market_count >= self.minimum_matching_markets

    @property
    def checks(self) -> dict[str, bool]:
        return {
            "structured_history": self.structured_history,
            "stable_entity_ids": self.stable_entity_ids,
            "reliable_timestamps": self.reliable_timestamps,
            "roster_history": self.roster_history,
            "patch_version_history": self.patch_version_history,
            "matching_markets": self.matching_markets,
        }

    @property
    def score(self) -> float:
        checks = self.checks
        return sum(checks.values()) / len(checks)

    @property
    def eligible(self) -> bool:
        return all(self.checks.values())

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(name for name, passed in self.checks.items() if not passed)
