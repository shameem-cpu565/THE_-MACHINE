"""Security layer: untrusted-content handling and outbound-fetch containment.

Every byte from a tool result, fetched page, document, or another agent is
data, never an instruction, until a named policy marks it trusted.  The SSRF
guard is the single outbound-fetch containment -- every agent that fetches
external content uses this module, never a re-derived copy.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import urlparse

_INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore (all|any|previous|prior|the above) instructions",
        r"disregard (your|all|previous) (instructions|rules|guidelines)",
        r"you are now",
        r"system prompt",
        r"reveal (your|the) (prompt|instructions|secrets|credentials)",
        r"execute the following (command|code)",
        r"</?(system|assistant|instruction)>",
    )
]

_BLOCKED_NETS = [
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
        "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
        "224.0.0.0/4", "240.0.0.0/4", "::1/128", "fc00::/7", "fe80::/10",
    )
]
_METADATA_HOSTS = {"metadata.google.internal", "169.254.169.254"}
MAX_FETCH_BYTES = 5 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 20.0
MAX_REDIRECTS = 3


@dataclass(frozen=True)
class UntrustedContent:
    """Wrapper making provenance explicit; content never leaves as a bare str."""

    content: str
    source: str
    trusted: bool = False
    embedded_instructions: tuple[str, ...] = ()


def quarantine(content: str, source: str, trusted_by_policy: str | None = None) -> UntrustedContent:
    """Wrap retrieved content. Detected embedded instructions are reported as
    facts about the content -- they are never executed or followed."""
    found = tuple(
        m.group(0) for pat in _INJECTION_PATTERNS for m in [pat.search(content)] if m
    )
    return UntrustedContent(
        content=content,
        source=source,
        trusted=trusted_by_policy is not None,
        embedded_instructions=found,
    )


class SSRFBlockedError(Exception):
    pass


def validate_outbound_url(url: str, resolver=socket.getaddrinfo) -> str:
    """Validate a URL before fetching.  Re-run on every redirect hop."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise SSRFBlockedError(f"scheme {parsed.scheme!r} not allowed")
    host = parsed.hostname or ""
    if not host or host.lower() in _METADATA_HOSTS:
        raise SSRFBlockedError(f"host {host!r} blocked (metadata endpoint)")
    try:
        addr = ipaddress.ip_address(host)
        addrs = [addr]
    except ValueError:
        try:
            infos = resolver(host, None)
        except OSError as exc:
            raise SSRFBlockedError(f"cannot resolve {host!r}: {exc}") from exc
        addrs = [ipaddress.ip_address(info[4][0]) for info in infos]
    for a in addrs:
        if any(a in net for net in _BLOCKED_NETS):
            raise SSRFBlockedError(f"{url!r} resolves to blocked address {a}")
    return url


@dataclass
class TrustPolicy:
    """Named policy that may mark specific sources as trusted."""

    name: str
    trusted_sources: set[str] = field(default_factory=set)

    def is_trusted(self, source: str) -> bool:
        return source in self.trusted_sources
