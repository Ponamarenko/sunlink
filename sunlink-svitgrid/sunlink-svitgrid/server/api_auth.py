"""
SunLink API authentication (Stage 83).

- REST: optional `X-API-Key` header check via constant-time comparison.
- WebSocket: browser cannot set custom headers, so a short-lived one-time
  ticket is issued by REST and passed as a WebSocket subprotocol
  (`Sec-WebSocket-Protocol`), never in the URL or query string.
- If no key is configured, auth is DISABLED and health reports it honestly.

No secrets are stored in source, logs, responses or telemetry messages.
"""

from __future__ import annotations

import hmac
import os
import secrets
import threading
import time
from typing import Dict, Optional

from fastapi import Header, HTTPException

API_KEY_ENV = "SUNLINK_API_KEY"
CORS_ORIGINS_ENV = "SUNLINK_CORS_ORIGINS"
WS_TICKET_PREFIX = "sunlink-ticket."
WS_TICKET_TTL_SECONDS = 30

_tickets: Dict[str, float] = {}
_ticket_lock = threading.Lock()


def configured_api_key() -> str:
    return os.getenv(API_KEY_ENV, "")


def auth_enabled() -> bool:
    return bool(configured_api_key())


def require_api_key(x_api_key: Optional[str] = Header(None, alias="X-API-Key")) -> None:
    """FastAPI dependency. No-op only when auth is explicitly not configured."""
    expected = configured_api_key()
    if not expected:
        return  # auth disabled; health must report auth_enabled=False
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        # Never echo the supplied key or the expected key in the error.
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def issue_ws_ticket() -> Dict[str, object]:
    if not auth_enabled():
        return {"ticket": "", "expires_in": 0, "auth_enabled": False}
    now = time.monotonic()
    with _ticket_lock:
        for token, expires in list(_tickets.items()):
            if expires <= now:
                _tickets.pop(token, None)
        token = secrets.token_urlsafe(24)
        _tickets[token] = now + WS_TICKET_TTL_SECONDS
    return {
        "ticket": token,
        "subprotocol": WS_TICKET_PREFIX + token,
        "expires_in": WS_TICKET_TTL_SECONDS,
        "auth_enabled": True,
    }


def consume_ws_ticket(subprotocols: Optional[str]) -> bool:
    """Single-use WS ticket check. Returns True only for a valid fresh ticket."""
    if not auth_enabled():
        return True
    if not subprotocols:
        return False
    ticket = ""
    for value in subprotocols.split(","):
        candidate = value.strip()
        if candidate.startswith(WS_TICKET_PREFIX):
            ticket = candidate[len(WS_TICKET_PREFIX):]
            break
    if not ticket:
        return False
    with _ticket_lock:
        expires = _tickets.pop(ticket, None)
    return expires is not None and expires > time.monotonic()


def auth_status() -> Dict[str, object]:
    """Non-secret status for health/diagnostics."""
    return {
        "auth_enabled": auth_enabled(),
        "api_key_env": API_KEY_ENV,
        "ws_ticket_ttl_seconds": WS_TICKET_TTL_SECONDS,
    }


def parse_cors_origins(raw: Optional[str]) -> list:
    """Explicit allowlist from `SUNLINK_CORS_ORIGINS` (comma-separated).

    - Empty / unset -> empty list: no cross-origin browser access at all.
    - `*` is rejected: with credentials enabled a wildcard is unsafe and
      Starlette would echo any Origin back. Non-http(s) or malformed
      entries are dropped rather than trusted.
    - Android (OkHttp) is not a browser and is unaffected by CORS.
    """
    origins = []
    for part in (raw or "").split(","):
        candidate = part.strip().rstrip("/")
        if not candidate or candidate == "*":
            continue
        if not (candidate.startswith("https://") or candidate.startswith("http://")):
            continue
        if any(ch.isspace() for ch in candidate) or "://" not in candidate:
            continue
        host = candidate.split("://", 1)[1]
        if not host or "/" in host or "?" in host or "#" in host or "@" in host:
            continue
        if candidate not in origins:
            origins.append(candidate)
    return origins


def cors_config() -> Dict[str, object]:
    """Non-secret CORS status for health/diagnostics."""
    origins = parse_cors_origins(os.getenv(CORS_ORIGINS_ENV))
    return {"cors_origins_count": len(origins), "cors_env": CORS_ORIGINS_ENV}
