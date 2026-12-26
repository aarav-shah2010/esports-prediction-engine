"""Pagination and provenance-preserving ingestion helpers.

The helpers accept already-approved read-only clients. They do not scrape web
pages, bypass controls, or expose any trading operation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Iterable

from .schemas import ApiPage


class IngestionError(RuntimeError):
    pass


def collect_kalshi_markets(client: object, *, status: str = "open", series_ticker: str | None = None, page_limit: int = 1000, max_pages: int = 100) -> tuple[ApiPage, ...]:
    """Collect cursor-paginated Kalshi pages with a repeated-cursor guard."""
    if page_limit <= 0 or max_pages <= 0:
        raise ValueError("page_limit and max_pages must be positive")
    pages: list[ApiPage] = []
    cursor: str | None = None
    seen: set[str] = set()
    for _ in range(max_pages):
        page = client.list_markets(limit=page_limit, cursor=cursor, status=status, series_ticker=series_ticker)
        pages.append(page)
        next_cursor = page.next_cursor
        if not next_cursor:
            return tuple(pages)
        if next_cursor in seen or next_cursor == cursor:
            raise IngestionError("provider returned a repeated pagination cursor")
        seen.add(next_cursor)
        cursor = next_cursor
    raise IngestionError("maximum page count reached before pagination completed")


def collect_kalshi_orderbooks(
    client: object,
    tickers: Iterable[str],
    *,
    depth: int | None = None,
    max_markets: int = 100,
) -> tuple[ApiPage, ...]:
    """Capture bounded, point-in-time Kalshi order books for explicit tickers.

    This deliberately does not discover tickers or place orders. Callers must
    first resolve and approve contracts, then pass a finite ticker list. The
    returned pages retain each request URL and capture timestamp for replay.
    """

    if max_markets <= 0:
        raise ValueError("max_markets must be positive")
    if depth is not None and depth <= 0:
        raise ValueError("depth must be positive when provided")
    pages: list[ApiPage] = []
    seen: set[str] = set()
    for raw_ticker in tickers:
        ticker = str(raw_ticker).strip()
        if not ticker or ticker in seen:
            continue
        if len(pages) >= max_markets:
            break
        seen.add(ticker)
        try:
            page = client.get_orderbook(ticker, depth=depth)
        except Exception as exc:
            raise IngestionError(f"order-book capture failed for {ticker}") from exc
        pages.append(page)
    return tuple(pages)


def collect_polymarket_orderbooks(
    client: object,
    asset_ids: Iterable[str],
    *,
    max_markets: int = 100,
) -> tuple[ApiPage, ...]:
    """Capture bounded Polymarket CLOB books for explicit token IDs."""

    if max_markets <= 0:
        raise ValueError("max_markets must be positive")
    pages: list[ApiPage] = []
    seen: set[str] = set()
    for raw_asset_id in asset_ids:
        asset_id = str(raw_asset_id).strip()
        if not asset_id or asset_id in seen:
            continue
        if len(pages) >= max_markets:
            break
        seen.add(asset_id)
        try:
            page = client.get_orderbook(asset_id)
        except Exception as exc:
            raise IngestionError(f"Polymarket order-book capture failed for {asset_id}") from exc
        pages.append(page)
    return tuple(pages)


def collect_pandascore_matches(
    client: object,
    *,
    per_page: int = 50,
    max_pages: int = 100,
    status: str | None = None,
    videogame_slug: str | None = None,
) -> tuple[ApiPage, ...]:
    """Collect bounded PandaScore page-numbered match data."""

    if not 1 <= per_page <= 1000 or max_pages <= 0:
        raise ValueError("per_page must be 1..1000 and max_pages must be positive")
    pages: list[ApiPage] = []
    for page_number in range(1, max_pages + 1):
        page = client.list_matches(page=page_number, per_page=per_page, status=status, videogame_slug=videogame_slug)
        pages.append(page)
        rows = page.payload.get("data", page.payload.get("matches", []))
        if not isinstance(rows, list):
            raise IngestionError("PandaScore match response lacks a list payload")
        if len(rows) < per_page:
            return tuple(pages)
    raise IngestionError("maximum PandaScore page count reached before pagination completed")


def collect_opendota_pro_matches(client: object, *, max_pages: int = 10, allow_truncated: bool = False) -> tuple[ApiPage, ...]:
    """Collect bounded OpenDota professional-match pages by match-id cursor.

    OpenDota commonly returns a full page while older rows remain. Callers
    that intentionally want a finite sample can set ``allow_truncated=True``;
    the returned pages are then explicitly a partial capture and must not be
    treated as a complete historical corpus.
    """

    if max_pages <= 0:
        raise ValueError("max_pages must be positive")
    pages: list[ApiPage] = []
    cursor: int | None = None
    seen: set[int] = set()
    for _ in range(max_pages):
        page = client.list_pro_matches(less_than_match_id=cursor)
        pages.append(page)
        rows = page.payload.get("data", page.payload.get("matches", []))
        if not isinstance(rows, list):
            raise IngestionError("OpenDota proMatches response lacks a list payload")
        ids = []
        for row in rows:
            if isinstance(row, dict) and str(row.get("match_id", "")).isdigit():
                ids.append(int(row["match_id"]))
        if not ids:
            return tuple(pages)
        next_cursor = min(ids)
        if next_cursor in seen or (cursor is not None and next_cursor >= cursor):
            raise IngestionError("OpenDota returned a repeated/non-decreasing match cursor")
        seen.add(next_cursor)
        cursor = next_cursor
        if len(rows) < 100:
            return tuple(pages)
    if allow_truncated:
        return tuple(pages)
    raise IngestionError("maximum OpenDota page count reached before pagination completed")


def collect_opendota_match_details(
    client: object,
    match_ids: Iterable[int | str],
    *,
    max_matches: int = 100,
) -> tuple[ApiPage, ...]:
    """Capture details only for an explicit, finite set of OpenDota IDs."""

    if max_matches <= 0:
        raise ValueError("max_matches must be positive")
    pages: list[ApiPage] = []
    seen: set[str] = set()
    for raw_match_id in match_ids:
        match_id = str(raw_match_id).strip()
        if not match_id or match_id in seen:
            continue
        if not match_id.isdigit() or int(match_id) <= 0:
            raise ValueError("OpenDota match IDs must be positive integers")
        if len(pages) >= max_matches:
            break
        seen.add(match_id)
        try:
            pages.append(client.get_match(match_id))
        except Exception as exc:
            raise IngestionError(f"OpenDota detail capture failed for {match_id}") from exc
    return tuple(pages)


def collect_polymarket_events(client: object, *, page_limit: int = 1000, max_pages: int = 100, tag_slug: str | None = None) -> tuple[ApiPage, ...]:
    """Collect offset-paginated Polymarket events, optionally by provider tag."""
    if page_limit <= 0 or max_pages <= 0:
        raise ValueError("page_limit and max_pages must be positive")
    pages: list[ApiPage] = []
    offset = 0
    for _ in range(max_pages):
        page = client.list_events(limit=page_limit, offset=offset, closed=False, tag_slug=tag_slug)
        pages.append(page)
        payload = page.payload
        rows = payload.get("events", payload.get("data", []))
        if not isinstance(rows, list) or len(rows) < page_limit:
            return tuple(pages)
        offset += page_limit
    raise IngestionError("maximum page count reached before pagination completed")


def write_jsonl(pages: Iterable[ApiPage], path: str | Path) -> int:
    """Write raw pages plus capture/request provenance as append-only JSONL."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with target.open("a", encoding="utf-8") as handle:
        for page in pages:
            record = {
                "captured_at": page.captured_at.isoformat(),
                "request_url": page.request_url,
                "next_cursor": page.next_cursor,
                "payload": dict(page.payload),
            }
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
            count += 1
    return count
