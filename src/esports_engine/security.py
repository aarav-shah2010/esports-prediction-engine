"""Network safety helpers for the read-only connectors.

No connector should be able to be pointed at an arbitrary host by a market
record or a user supplied URL.  ``UrlAllowlist`` therefore validates scheme,
host, credentials, and port before a request is made.  Subdomains are not
implicitly trusted: hosts must be listed explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit


KALSHI_OFFICIAL_HOSTS = frozenset(
    {"api.elections.kalshi.com", "api.kalshi.com", "external-api.kalshi.com"}
)
POLYMARKET_OFFICIAL_HOSTS = frozenset(
    {"gamma-api.polymarket.com", "clob.polymarket.com", "data-api.polymarket.com"}
)
PANDASCORE_OFFICIAL_HOSTS = frozenset({"api.pandascore.co"})
OPENDOTA_OFFICIAL_HOSTS = frozenset({"api.opendota.com"})
RIOT_DATADRAGON_OFFICIAL_HOSTS = frozenset({"ddragon.leagueoflegends.com"})

__all__ = [
    "KALSHI_OFFICIAL_HOSTS",
    "POLYMARKET_OFFICIAL_HOSTS",
    "PANDASCORE_OFFICIAL_HOSTS",
    "OPENDOTA_OFFICIAL_HOSTS",
    "RIOT_DATADRAGON_OFFICIAL_HOSTS",
    "UnsafeUrlError",
    "UrlAllowlist",
    "validate_url",
]


class UnsafeUrlError(ValueError):
    """Raised when a URL falls outside an explicitly allowed origin."""


@dataclass(frozen=True)
class UrlAllowlist:
    """An exact-host HTTPS allowlist.

    ``hosts`` is normalized to lower case and excludes credentials and wildcard
    syntax.  The class is intentionally strict to prevent SSRF through a
    redirect-like hostname such as ``api.kalshi.com.attacker.example``.
    """

    hosts: frozenset[str] = field(default_factory=frozenset)
    schemes: frozenset[str] = field(default_factory=lambda: frozenset({"https"}))
    # Explicit HTTPS port 443 is equivalent to the implicit default.  Other
    # ports must be opted into by the caller (useful for a local test proxy).
    ports: frozenset[int] = field(default_factory=lambda: frozenset({443}))

    def __post_init__(self) -> None:
        normalized = frozenset(h.strip().lower().rstrip(".") for h in self.hosts)
        if not normalized or any(not h or "*" in h or "/" in h for h in normalized):
            raise ValueError("hosts must contain one or more exact hostnames")
        if not self.schemes or any(s.lower() != "https" for s in self.schemes):
            raise ValueError("only HTTPS is supported by official connectors")
        if any(p < 1 or p > 65535 for p in self.ports):
            raise ValueError("ports must be between 1 and 65535")
        object.__setattr__(self, "hosts", normalized)
        object.__setattr__(self, "schemes", frozenset(s.lower() for s in self.schemes))

    def validate(self, url: str) -> str:
        """Validate and return *url* unchanged.

        Fragments are rejected because they are not sent to the server and can
        hide an accidental malformed endpoint.  A host with an explicit port
        is allowed only when that port was explicitly configured.
        """

        if not isinstance(url, str) or len(url) > 4096:
            raise UnsafeUrlError("URL must be a short string")
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        try:
            port = parts.port
        except ValueError as exc:
            raise UnsafeUrlError("invalid URL port") from exc
        if parts.scheme.lower() not in self.schemes:
            raise UnsafeUrlError("only HTTPS URLs are allowed")
        if parts.username is not None or parts.password is not None:
            raise UnsafeUrlError("URL credentials are not allowed")
        if not host or host not in self.hosts:
            raise UnsafeUrlError(f"host is not allowlisted: {host or '<missing>'}")
        if parts.fragment:
            raise UnsafeUrlError("URL fragments are not allowed")
        if port is not None and port not in self.ports:
            raise UnsafeUrlError("explicit port is not allowlisted")
        return url


def validate_url(url: str, hosts: frozenset[str] | set[str]) -> str:
    """Convenience wrapper for validating an exact-host official URL."""

    return UrlAllowlist(frozenset(hosts)).validate(url)
