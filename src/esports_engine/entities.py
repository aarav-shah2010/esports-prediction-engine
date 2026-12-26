"""Conservative team/player alias resolution."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


class EntityResolutionError(ValueError):
    pass


def normalize_alias(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("entity alias must be a non-empty string")
    text = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[^a-z0-9]+", "", text)


@dataclass(frozen=True)
class Entity:
    entity_id: str
    display_name: str
    kind: str = "team"


class EntityResolver:
    """Resolve only explicitly registered aliases; unknowns fail closed."""

    def __init__(self) -> None:
        self._entities: dict[str, Entity] = {}
        self._aliases: dict[str, set[str]] = {}

    def register(self, entity: Entity, aliases: tuple[str, ...] = ()) -> None:
        if not entity.entity_id or not entity.display_name:
            raise ValueError("entity_id and display_name are required")
        if entity.entity_id in self._entities:
            raise ValueError(f"entity already registered: {entity.entity_id}")
        self._entities[entity.entity_id] = entity
        for raw in (entity.display_name, *aliases):
            key = normalize_alias(raw)
            ids = self._aliases.setdefault(key, set())
            ids.add(entity.entity_id)

    def resolve(self, raw: str) -> Entity:
        key = normalize_alias(raw)
        ids = self._aliases.get(key, set())
        if not ids:
            raise EntityResolutionError(f"unknown entity alias: {raw}")
        if len(ids) > 1:
            raise EntityResolutionError(f"ambiguous entity alias: {raw}")
        return self._entities[next(iter(ids))]

    def resolve_kind(self, raw: str, kind: str) -> Entity:
        """Resolve an explicitly registered alias and enforce its entity type."""

        entity = self.resolve(raw)
        if entity.kind != kind:
            raise EntityResolutionError(
                f"entity alias {raw!r} resolved to {entity.kind}, expected {kind}"
            )
        return entity

    def aliases(self) -> dict[str, tuple[str, ...]]:
        return {key: tuple(sorted(values)) for key, values in self._aliases.items()}
