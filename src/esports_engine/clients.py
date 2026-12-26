"""GET-only clients for the public Kalshi and Polymarket APIs.

These clients intentionally expose only read operations.  They do not accept
an HTTP method parameter, credentials, or arbitrary redirect destinations, and
they return :class:`~esports_engine.schemas.ApiPage` objects that retain the
request URL and capture timestamp for point-in-time joins.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Mapping
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .rate_limit import RateLimiter
from .schemas import ApiPage
from .security import (
    KALSHI_OFFICIAL_HOSTS,
    OPENDOTA_OFFICIAL_HOSTS,
    PANDASCORE_OFFICIAL_HOSTS,
    POLYMARKET_OFFICIAL_HOSTS,
    RIOT_DATADRAGON_OFFICIAL_HOSTS,
    UrlAllowlist,
)

_MAX_RESPONSE_BYTES = 20 * 1024 * 1024

__all__ = [
    "ApiClientError",
    "ApiHttpError",
    "KalshiClient",
    "PolymarketClient",
    "PandaScoreClient",
    "OpenDotaClient",
    "RiotDataDragonClient",
]


class ApiClientError(RuntimeError):
    """Base error raised for transport or response failures."""


class ApiHttpError(ApiClientError):
    """A non-success HTTP response from an official endpoint."""

    def __init__(self, status: int, url: str, body: str = "", retry_after_seconds: float | None = None) -> None:
        super().__init__(f"GET {url} failed with HTTP {status}")
        self.status, self.url, self.body, self.retry_after_seconds = status, url, body, retry_after_seconds


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:  # type: ignore[override]
        raise ApiClientError(f"unexpected redirect from allowlisted API: {newurl}")


def _stdlib_transport(url: str, headers: Mapping[str, str], timeout: float) -> Any:
    opener = build_opener(_NoRedirect())
    request = Request(url, headers=dict(headers), method="GET")
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(response.status)
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    if int(content_length) > _MAX_RESPONSE_BYTES:
                        raise ApiClientError("GET response exceeds the configured size limit")
                except ValueError as exc:
                    raise ApiClientError("GET response has an invalid Content-Length") from exc
            raw_body = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw_body) > _MAX_RESPONSE_BYTES:
                raise ApiClientError("GET response exceeds the configured size limit")
            body = raw_body.decode("utf-8")
    except ApiClientError:
        raise
    except HTTPError as exc:
        try:
            body = exc.read(64 * 1024).decode("utf-8")
        except Exception:
            body = ""
        retry_after: float | None = None
        raw_retry_after = exc.headers.get("Retry-After") if exc.headers else None
        if raw_retry_after:
            try:
                retry_after = max(0.0, float(raw_retry_after))
            except (TypeError, ValueError):
                try:
                    retry_after = max(0.0, (parsedate_to_datetime(raw_retry_after).astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    retry_after = None
        raise ApiHttpError(int(exc.code), url, body, retry_after) from exc
    except Exception as exc:  # pragma: no cover - exact urllib error varies by platform
        raise ApiClientError(f"GET {url} transport failed: {exc}") from exc
    if status < 200 or status >= 300:
        raise ApiHttpError(status, url, body)
    try:
        return json.loads(body) if body else {}
    except json.JSONDecodeError as exc:
        raise ApiClientError(f"GET {url} returned invalid JSON") from exc


Transport = Callable[[str, Mapping[str, str], float], Any]


@dataclass
class _GetOnlyClient:
    base_url: str
    allowlist: UrlAllowlist
    rate_limiter: RateLimiter
    timeout: float = 15.0
    user_agent: str = "esports-engine-readonly/0.1"
    transport: Transport = _stdlib_transport
    max_retries: int = 2
    retry_backoff_seconds: float = 0.25
    max_retry_delay_seconds: float = 30.0
    sleep: Callable[[float], None] = time.sleep
    auth_header: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.timeout <= 0:
            raise ValueError("timeout must be positive")
        if self.max_retries < 0 or self.retry_backoff_seconds < 0 or self.max_retry_delay_seconds < 0:
            raise ValueError("retry settings must be non-negative")
        if self.auth_header is not None and any(char in self.auth_header for char in "\r\n"):
            raise ValueError("auth_header contains unsafe control characters")
        self.base_url = self._normalize_base(self.base_url)

    def _normalize_base(self, value: str) -> str:
        checked = self.allowlist.validate(value.rstrip("/"))
        parts = urlsplit(checked)
        if parts.query or parts.fragment:
            raise ValueError("base_url cannot contain query or fragment")
        return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))

    def _url(self, path: str, params: Mapping[str, Any] | None = None, *, base_url: str | None = None) -> str:
        if not path.startswith("/") or "//" in path or ".." in path.split("/"):
            raise ValueError("endpoint path must be an absolute, local path")
        root = self.base_url if base_url is None else self._normalize_base(base_url)
        url = f"{root}{path}"
        if params:
            query = {k: v for k, v in params.items() if v is not None}
            if query:
                url += "?" + urlencode(query, doseq=True)
        return self.allowlist.validate(url)

    def _get(self, path: str, params: Mapping[str, Any] | None = None, *, base_url: str | None = None) -> ApiPage:
        url = self._url(path, params, base_url=base_url)
        payload: Any = None
        for attempt in range(self.max_retries + 1):
            self.rate_limiter.acquire()
            try:
                headers = {"Accept": "application/json", "User-Agent": self.user_agent}
                if self.auth_header:
                    headers["Authorization"] = self.auth_header
                payload = self.transport(url, headers, self.timeout)
                break
            except ApiClientError as exc:
                retryable = isinstance(exc, ApiHttpError) and (exc.status == 429 or exc.status >= 500)
                retryable = retryable or (not isinstance(exc, ApiHttpError) and "transport failed" in str(exc))
                if not retryable or attempt >= self.max_retries:
                    raise
                retry_after = exc.retry_after_seconds if isinstance(exc, ApiHttpError) else None
                delay = self.retry_backoff_seconds * (2 ** attempt)
                if retry_after is not None:
                    delay = max(delay, retry_after)
                delay = min(delay, self.max_retry_delay_seconds)
                self.sleep(delay)
            except Exception as exc:
                # Unknown exceptions may be programming, validation, or policy
                # failures.  Retrying them can duplicate requests and mask the
                # real defect, so only explicit transient ApiClientError cases
                # above are retried.
                raise ApiClientError(f"GET {url} transport failed: {type(exc).__name__}") from exc
        if isinstance(payload, Mapping):
            normalized = dict(payload)
        else:
            normalized = {"data": payload}
        captured_at = datetime.now(timezone.utc)
        return ApiPage(normalized, captured_at, _next_cursor(normalized), url)


def _next_cursor(payload: Mapping[str, Any]) -> str | None:
    for key in ("next_cursor", "cursor", "nextCursor"):
        value = payload.get(key)
        if value not in (None, ""):
            return str(value)
    pagination = payload.get("pagination")
    if isinstance(pagination, Mapping):
        for key in ("next_cursor", "cursor", "nextCursor"):
            value = pagination.get(key)
            if value not in (None, ""):
                return str(value)
    return None


class KalshiClient(_GetOnlyClient):
    """Public Kalshi market-data connector (no order endpoints)."""

    def __init__(
        self,
        base_url: str = "https://api.elections.kalshi.com",
        *,
        rate_limiter: RateLimiter | None = None,
        timeout: float = 15.0,
        transport: Transport = _stdlib_transport,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(base_url, UrlAllowlist(KALSHI_OFFICIAL_HOSTS), rate_limiter or RateLimiter(5), timeout=timeout, transport=transport, max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds, sleep=sleep)

    @staticmethod
    def _ticker(value: str) -> str:
        if not value or "/" in value or "?" in value or "#" in value:
            raise ValueError("ticker must be a non-empty path-safe identifier")
        return quote(value, safe="._-:")

    def list_markets(self, *, limit: int | None = None, cursor: str | None = None, status: str | None = None, series_ticker: str | None = None, event_ticker: str | None = None) -> ApiPage:
        if limit is not None and not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        return self._get("/trade-api/v2/markets", {"limit": limit, "cursor": cursor, "status": status, "series_ticker": series_ticker, "event_ticker": event_ticker})

    def get_market(self, ticker: str) -> ApiPage:
        return self._get(f"/trade-api/v2/markets/{self._ticker(ticker)}")

    def get_orderbook(self, ticker: str, *, depth: int | None = None) -> ApiPage:
        if depth is not None and not 1 <= depth <= 1000:
            raise ValueError("depth must be between 1 and 1000")
        return self._get(f"/trade-api/v2/markets/{self._ticker(ticker)}/orderbook", {"depth": depth})

    def list_trades(self, ticker: str, *, limit: int | None = None, cursor: str | None = None, min_ts: int | None = None, max_ts: int | None = None) -> ApiPage:
        if limit is not None and not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        return self._get(f"/trade-api/v2/markets/{self._ticker(ticker)}/trades", {"limit": limit, "cursor": cursor, "min_ts": min_ts, "max_ts": max_ts})

    def get_event(self, event_ticker: str) -> ApiPage:
        return self._get(f"/trade-api/v2/events/{self._ticker(event_ticker)}")


class PolymarketClient(_GetOnlyClient):
    """Public Gamma/CLOB market-data connector (no signed trading calls)."""

    def __init__(
        self,
        gamma_url: str = "https://gamma-api.polymarket.com",
        clob_url: str = "https://clob.polymarket.com",
        *,
        rate_limiter: RateLimiter | None = None,
        timeout: float = 15.0,
        transport: Transport = _stdlib_transport,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._poly_allowlist = UrlAllowlist(POLYMARKET_OFFICIAL_HOSTS)
        super().__init__(gamma_url, self._poly_allowlist, rate_limiter or RateLimiter(5), timeout=timeout, transport=transport, max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds, sleep=sleep)
        self.clob_url = self._normalize_base(clob_url)

    @staticmethod
    def _id(value: str) -> str:
        if not value or "/" in value or "?" in value or "#" in value:
            raise ValueError("identifier must be a non-empty path-safe value")
        return quote(value, safe="._-:")

    def list_events(self, *, limit: int | None = None, offset: int | None = None, closed: bool | None = None, tag_slug: str | None = None, tag: str | None = None) -> ApiPage:
        if limit is not None and not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset is not None and offset < 0:
            raise ValueError("offset must be non-negative")
        if tag_slug is not None and tag is not None:
            raise ValueError("provide tag_slug, not both tag_slug and tag")
        # ``tag`` is retained as a compatibility alias, but the documented
        # provider parameter is ``tag_slug``.
        return self._get("/events", {"limit": limit, "offset": offset, "closed": str(closed).lower() if closed is not None else None, "tag_slug": tag_slug or tag})

    def list_sports(self) -> ApiPage:
        """Return provider sports metadata, including tag/series mappings."""
        return self._get("/sports")

    def list_markets(self, *, limit: int | None = None, offset: int | None = None, closed: bool | None = None) -> ApiPage:
        if limit is not None and not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset is not None and offset < 0:
            raise ValueError("offset must be non-negative")
        return self._get("/markets", {"limit": limit, "offset": offset, "closed": str(closed).lower() if closed is not None else None})

    def get_market(self, condition_id: str) -> ApiPage:
        return self._get(f"/markets/{self._id(condition_id)}")

    def get_orderbook(self, token_id: str) -> ApiPage:
        return self._get("/book", {"token_id": token_id}, base_url=self.clob_url)

    def get_price(self, token_id: str, *, side: str = "BUY") -> ApiPage:
        if side.upper() not in {"BUY", "SELL"}:
            raise ValueError("side must be BUY or SELL")
        return self._get("/price", {"token_id": token_id, "side": side.upper()}, base_url=self.clob_url)

    def list_trades(self, *, market: str | None = None, asset_id: str | None = None, limit: int | None = None, before: str | None = None, after: str | None = None) -> ApiPage:
        if not market and not asset_id:
            raise ValueError("market or asset_id is required")
        if limit is not None and not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        return self._get("/trades", {"market": market, "asset_id": asset_id, "limit": limit, "before": before, "after": after}, base_url=self.clob_url)


class PandaScoreClient(_GetOnlyClient):
    """Read-only PandaScore fixtures/historical-data connector.

    A caller must provide an approved Bearer token explicitly. The token is
    held in memory for request headers only and is never added to URLs or
    ``ApiPage.request_url``. This class has no write/order methods.
    """

    def __init__(
        self,
        token: str,
        base_url: str = "https://api.pandascore.co",
        *,
        rate_limiter: RateLimiter | None = None,
        timeout: float = 15.0,
        transport: Transport = _stdlib_transport,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(token, str) or not token.strip():
            raise ValueError("an approved PandaScore token is required")
        super().__init__(base_url, UrlAllowlist(PANDASCORE_OFFICIAL_HOSTS), rate_limiter or RateLimiter(2), timeout=timeout, transport=transport, max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds, sleep=sleep, auth_header=f"Bearer {token.strip()}")

    @staticmethod
    def _id(value: str) -> str:
        if not value or "/" in value or "?" in value or "#" in value:
            raise ValueError("identifier must be a non-empty path-safe value")
        return quote(value, safe="._-:")

    @staticmethod
    def _page(value: int, name: str) -> int:
        if not 1 <= value <= 1000:
            raise ValueError(f"{name} must be between 1 and 1000")
        return value

    def list_matches(
        self,
        *,
        page: int = 1,
        per_page: int = 50,
        status: str | None = None,
        videogame_slug: str | None = None,
    ) -> ApiPage:
        page = self._page(page, "page")
        per_page = self._page(per_page, "per_page")
        return self._get("/matches", {"page": page, "per_page": per_page, "filter[status]": status, "filter[videogame_slug]": videogame_slug})

    def get_match(self, match_id: str) -> ApiPage:
        return self._get(f"/matches/{self._id(match_id)}")

    def list_tournaments(self, *, page: int = 1, per_page: int = 50, videogame_slug: str | None = None) -> ApiPage:
        page = self._page(page, "page")
        per_page = self._page(per_page, "per_page")
        return self._get("/tournaments", {"page": page, "per_page": per_page, "filter[videogame_slug]": videogame_slug})

    def get_game(self, videogame_prefix: str, game_id: str) -> ApiPage:
        prefix = str(videogame_prefix).lower().strip()
        if prefix not in {"csgo", "lol", "dota2", "valorant"}:
            raise ValueError("unsupported PandaScore videogame prefix")
        return self._get(f"/{prefix}/games/{self._id(game_id)}")


class OpenDotaClient(_GetOnlyClient):
    """GET-only OpenDota research connector; no account or write methods."""

    def __init__(
        self,
        base_url: str = "https://api.opendota.com",
        *,
        rate_limiter: RateLimiter | None = None,
        timeout: float = 15.0,
        transport: Transport = _stdlib_transport,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(base_url, UrlAllowlist(OPENDOTA_OFFICIAL_HOSTS), rate_limiter or RateLimiter(1), timeout=timeout, transport=transport, max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds, sleep=sleep)

    @staticmethod
    def _id(value: int | str) -> str:
        text = str(value).strip()
        if not text.isdigit():
            raise ValueError("OpenDota identifiers must be numeric")
        return text

    def list_pro_matches(self, *, less_than_match_id: int | None = None) -> ApiPage:
        if less_than_match_id is not None and less_than_match_id <= 0:
            raise ValueError("less_than_match_id must be positive")
        return self._get("/api/proMatches", {"less_than_match_id": less_than_match_id})

    def get_match(self, match_id: int | str) -> ApiPage:
        return self._get(f"/api/matches/{self._id(match_id)}")

    def get_team(self, team_id: int | str) -> ApiPage:
        return self._get(f"/api/teams/{self._id(team_id)}")

    def list_leagues(self) -> ApiPage:
        return self._get("/api/leagues")


class RiotDataDragonClient(_GetOnlyClient):
    """Read-only Riot Data Dragon static patch-data connector."""

    def __init__(
        self,
        base_url: str = "https://ddragon.leagueoflegends.com",
        *,
        rate_limiter: RateLimiter | None = None,
        timeout: float = 15.0,
        transport: Transport = _stdlib_transport,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(base_url, UrlAllowlist(RIOT_DATADRAGON_OFFICIAL_HOSTS), rate_limiter or RateLimiter(1), timeout=timeout, transport=transport, max_retries=max_retries, retry_backoff_seconds=retry_backoff_seconds, sleep=sleep)

    @staticmethod
    def _segment(value: str, name: str) -> str:
        text = str(value).strip()
        if not text or "/" in text or "?" in text or "#" in text or ".." in text:
            raise ValueError(f"{name} must be a path-safe identifier")
        return quote(text, safe="._-")

    def list_versions(self) -> ApiPage:
        return self._get("/api/versions.json")

    def get_realms(self, region: str = "na") -> ApiPage:
        return self._get(f"/realms/{self._segment(region, 'region')}.json")

    def get_champion_data(self, version: str, champion: str, *, locale: str = "en_US") -> ApiPage:
        return self._get(f"/cdn/{self._segment(version, 'version')}/data/{self._segment(locale, 'locale')}/champion/{self._segment(champion, 'champion')}.json")
