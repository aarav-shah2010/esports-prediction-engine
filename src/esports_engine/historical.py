"""Normalize settled binary match-winner contracts into game labels.

This uses settlement outcomes only as labels. It deliberately ignores prices,
volume, and order-book fields so the resulting game-only baseline remains
independent of market pricing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping


@dataclass(frozen=True)
class SettledMatch:
    match_id: str
    game: str
    team_a: str
    team_b: str
    winner: str
    close_time: datetime
    source: str


def _parse_match_title(title: str, game: str) -> tuple[str, str, str] | None:
    # Exchange titles have inconsistent game casing (for example,
    # ``Valorant`` versus ``VALORANT``). Match the grammar case-insensitively
    # while preserving the original entity spelling for later resolution.
    pattern = rf"Will (.+) win the (.+) vs\. (.+) {re.escape(game)} match\?"
    matched = re.fullmatch(pattern, title, flags=re.IGNORECASE)
    if matched is None:
        return None
    winner, team_a, team_b = (part.strip() for part in matched.groups())
    if not winner or not team_a or not team_b or winner not in {team_a, team_b}:
        return None
    return team_a, team_b, winner


def settled_rows_to_matches(rows: Iterable[Mapping[str, object]], *, game: str, source: str = "kalshi") -> tuple[SettledMatch, ...]:
    # Pagination retries and overlapping captures can repeat a market row.
    # Deduplicate by the provider market ticker before grouping YES/NO legs;
    # otherwise a valid event can be discarded as if it had multiple YES
    # contracts.
    deduplicated: dict[str, Mapping[str, object]] = {}
    without_id: list[Mapping[str, object]] = []
    for row in rows:
        ticker = str(row.get("ticker") or "").strip()
        if ticker:
            deduplicated[ticker] = row
        else:
            without_id.append(row)
    normalized_rows = [*deduplicated.values(), *without_id]
    grouped: dict[str, list[Mapping[str, object]]] = {}
    for row in normalized_rows:
        if str(row.get("result", "")).lower() not in {"yes", "no"}:
            continue
        event_id = str(row.get("event_ticker") or "")
        if event_id:
            grouped.setdefault(event_id, []).append(row)
    output: list[SettledMatch] = []
    for event_id, contracts in grouped.items():
        yes_rows = [row for row in contracts if str(row.get("result", "")).lower() == "yes"]
        if len(yes_rows) != 1:
            continue
        parsed = _parse_match_title(str(yes_rows[0].get("title") or ""), game)
        if parsed is None:
            continue
        team_a, team_b, winner = parsed
        raw_time = str(yes_rows[0].get("close_time") or "").replace("Z", "+00:00")
        try:
            close_time = datetime.fromisoformat(raw_time)
        except ValueError:
            continue
        output.append(SettledMatch(event_id, game, team_a, team_b, winner, close_time, source))
    return tuple(sorted(output, key=lambda item: (item.close_time, item.match_id)))


def load_settled_json(path: str | Path, *, game: str, source: str = "kalshi") -> tuple[SettledMatch, ...]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return settled_rows_to_matches(data.get("markets", []), game=game, source=source)
