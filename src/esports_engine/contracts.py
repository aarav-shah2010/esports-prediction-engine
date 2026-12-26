"""Contract-to-match resolution with fail-closed ambiguity handling."""

from __future__ import annotations

import re
import json
from datetime import datetime, timezone
from typing import Mapping

from .schemas import MarketContract


class ContractResolutionError(ValueError):
    pass


class ContractResolver:
    """Resolve only explicit binary match-winner contract questions."""

    _PATTERN = re.compile(r"^Will (?P<winner>.+?) win the (?P<a>.+?) vs\. (?P<b>.+?) (?P<game>CS2|Dota 2|League of Legends|Valorant) match\?$", re.I)
    _POLY_PATTERN = re.compile(
        r"^(?P<game>CS2|Counter[- ]Strike 2|Dota 2|League of Legends|LoL|Valorant):\s*"
        r"(?P<a>.+?)\s+vs\.?\s+(?P<b>.+?)"
        r"(?:\s+-\s+Map\s+(?P<map>\d+)\s+Winner"
        r"|\s+\(?(?P<format>BO[135])\)?(?:\s+-\s+.*)?)?$",
        re.I,
    )
    _POLY_PROP_TOKENS = ("games total", "handicap", "total rounds", "rounds handicap", "over/under")

    @classmethod
    def kalshi_match_contract(cls, row: Mapping[str, object], *, captured_at: datetime | None = None) -> MarketContract:
        question = str(row.get("title") or row.get("subtitle") or "").strip()
        market_id = str(row.get("ticker") or "").strip()
        if not market_id or not question:
            raise ContractResolutionError("market row lacks ticker or question")
        match = cls._PATTERN.match(question)
        if match is None:
            raise ContractResolutionError("question is not an explicit supported match-winner contract")
        winner, team_a, team_b = match.group("winner"), match.group("a"), match.group("b")
        if winner not in {team_a, team_b}:
            raise ContractResolutionError("winner is not one of the matchup participants")
        open_time = cls._time(row.get("open_time"))
        close_time = cls._time(row.get("close_time"))
        captured_at = captured_at or datetime.now(timezone.utc)
        if captured_at.tzinfo is None:
            raise ContractResolutionError("captured_at must be timezone-aware")
        return MarketContract(
            venue="kalshi",
            market_id=market_id,
            question=question,
            event_id=str(row.get("event_ticker") or "") or None,
            title=f"{match.group('game')} match: {team_a} vs. {team_b}",
            status=str(row.get("status") or "unknown"),
            open_time=open_time,
            close_time=close_time,
            scheduled_time=cls._time(row.get("occurrence_datetime")),
            resolution_rules=str(row.get("rules_primary") or row.get("rules") or ""),
            captured_at=captured_at,
            source_url="https://external-api.kalshi.com/trade-api/v2/markets/" + market_id,
            participant_a=team_a,
            participant_b=team_b,
            game_title=match.group("game"),
        )

    @classmethod
    def polymarket_match_contract(
        cls,
        row: Mapping[str, object],
        *,
        event_id: str | None = None,
        captured_at: datetime | None = None,
    ) -> MarketContract:
        """Resolve a Polymarket two-team match or map-winner market.

        Nested Gamma event records often encode outcomes and CLOB token IDs as
        JSON strings. Props, totals, handicaps, tournament winners, and any
        market whose two outcomes do not equal the parsed teams are rejected.
        """

        market_id = str(row.get("id") or row.get("conditionId") or "").strip()
        question = str(row.get("question") or row.get("title") or "").strip()
        if not market_id or not question:
            raise ContractResolutionError("Polymarket market lacks id or question")
        lowered = question.casefold()
        if any(token in lowered for token in cls._POLY_PROP_TOKENS):
            raise ContractResolutionError("Polymarket market is a prop/total/handicap, not a winner market")
        match = cls._POLY_PATTERN.fullmatch(question)
        if match is None:
            raise ContractResolutionError("question is not an explicit supported Polymarket match/map winner")
        game = match.group("game")
        game = {"counter-strike 2": "CS2", "counter strike 2": "CS2", "lol": "League of Legends"}.get(game.casefold(), game)
        team_a, team_b = match.group("a").strip(), match.group("b").strip()
        if not team_a or not team_b or team_a.casefold() == team_b.casefold():
            raise ContractResolutionError("Polymarket participants are missing or identical")
        outcomes = row.get("outcomes", [])
        tokens = row.get("clobTokenIds") or row.get("clob_token_ids") or []
        for name, raw in (("outcomes", outcomes), ("clobTokenIds", tokens)):
            if isinstance(raw, str):
                try:
                    raw = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ContractResolutionError(f"Polymarket {name} is not valid JSON") from exc
            if not isinstance(raw, list) or len(raw) != 2 or any(not str(item).strip() for item in raw):
                raise ContractResolutionError(f"Polymarket {name} must contain exactly two values")
            if name == "outcomes":
                outcomes = [str(item).strip() for item in raw]
            else:
                tokens = [str(item).strip() for item in raw]
        if {str(item).casefold() for item in outcomes} != {team_a.casefold(), team_b.casefold()}:
            raise ContractResolutionError("Polymarket outcomes do not match the parsed participants")
        # The provider can expose both date-only ``*Iso`` fields and
        # timezone-aware timestamps. Prefer the latter for point-in-time joins.
        open_time = cls._time(row.get("startDate") or row.get("startDateIso"))
        close_time = cls._time(row.get("endDate") or row.get("endDateIso"))
        scheduled_time = cls._time(row.get("gameStartTime") or row.get("eventStartTime"))
        captured_at = captured_at or datetime.now(timezone.utc)
        if captured_at.tzinfo is None:
            raise ContractResolutionError("captured_at must be timezone-aware")
        map_number = int(match.group("map")) if match.group("map") else None
        series_format = match.group("format").upper() if match.group("format") else None
        return MarketContract(
            venue="polymarket",
            market_id=market_id,
            question=question,
            event_id=str(event_id or row.get("event_id") or row.get("eventId") or "") or None,
            title=f"{game} {'map ' + str(map_number) if map_number else 'series'} winner: {team_a} vs. {team_b}",
            yes_token_id=tokens[0],
            no_token_id=tokens[1],
            status="closed" if bool(row.get("closed")) else "open",
            open_time=open_time,
            close_time=close_time,
            scheduled_time=scheduled_time,
            resolution_rules=str(row.get("description") or row.get("resolutionSource") or ""),
            captured_at=captured_at,
            source_url="https://gamma-api.polymarket.com/markets/" + market_id,
            participant_a=team_a,
            participant_b=team_b,
            game_title=game,
            map_number=map_number,
            series_format=series_format,
        )

    @staticmethod
    def _time(value: object) -> datetime | None:
        if value in (None, ""):
            return None
        try:
            text = str(value).replace("Z", "+00:00")
            result = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ContractResolutionError("invalid market timestamp") from exc
        if result.tzinfo is None:
            raise ContractResolutionError("market timestamp must be timezone-aware")
        return result.astimezone(timezone.utc)
