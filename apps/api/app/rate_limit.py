"""Shared rate limiter (slowapi).

The limit applies to the *write* routes only (upload, delete). The web UI
polls the read routes every 2 s on several queries at once; a global
per-minute limit on reads would answer 429 to a normal browsing session.

Before this module the ``Limiter`` was created in ``main.py`` but no route
was decorated and ``SlowAPIMiddleware`` was never added, so nothing was
limited at all.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings

# key_style="endpoint": count per route, not per URL — otherwise every
# DELETE /jobs/<id> would get its own counter and never be limited.
limiter = Limiter(key_func=get_remote_address, key_style="endpoint")


def write_limit() -> str:
    """Read at request time so tests / env changes apply without a reload."""
    return f"{get_settings().rate_limit_per_minute}/minute"
