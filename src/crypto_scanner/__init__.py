"""Crypto scanner: start it on its own or inside a host website, and the functions
a host can use."""

from importlib.metadata import PackageNotFoundError, version
from typing import Any

from . import jobs
from .db import close_db, init_scanner_db
from .health import scanner_health
from .networks import refresh_networks
from .overview import crypto_today
from .settings import (
    ACCESS,
    ENV_VARS,
    MODE_LIVE,
    MODE_NAMES,
    MODE_OFF,
    MODE_WATCH,
    MONITORS,
    SETTINGS,
    current_mode,
    forced_mode,
    setup,
)
from .w3 import close_w3
from .website import add_web_routes

try:
    __version__ = version("crypto-scanner-bot")
except PackageNotFoundError:
    __version__ = "0.0.0"

__all__ = [
    "__version__",
    "add_web_routes",
    "crypto_tile",
    "crypto_today",
    "scanner_health",
    "scanner_modes",
    "start_scanner",
    "stop_scanner",
]


def scanner_modes() -> dict[str, str]:
    """Each monitor's mode for this run, as {"trending": "watch"}.

    Values are "off", "watch" or "live", after any cap set at start-up.
    """
    names = {MODE_OFF: "off", MODE_WATCH: "watch", MODE_LIVE: "live"}
    return {monitor: names[current_mode(monitor)] for monitor in MONITORS}


def crypto_tile(prefix: str = "/scanner") -> dict[str, str]:
    """A tile for a host's home page that opens the scanner, as
    {"title": "Crypto", "sub": ..., "href": ..., "note": ...}. note is "2 alerts"
    while alerts wait on the Health page, else "". Use the same prefix as
    add_web_routes."""
    waiting = len(ACCESS["alerts"])
    return {
        "title": "Crypto",
        "sub": "Scanner and balances",
        "href": "/" + prefix.strip("/") + "/",
        "note": f"{waiting} alert{'s' if waiting != 1 else ''}" if waiting else "",
    }


async def start_scanner(env_prefix: str | None = None, **options: Any) -> None:
    """Start the scanner's monitors and health check on their own timers.

    env_prefix: prefix for its environment variables, none on its own and
    "SCANNER_" inside a host.
    options: settings that override the environment, such as timezone,
    mode="off", or from a host: signed_in (a function of the request that says
    whether the owner is logged in to the host), login_url (where to send them
    when not), secret_key, and notify (called with each alert's text).
    """
    setup("" if env_prefix is None else env_prefix, **options)
    prefix = SETTINGS.env_prefix
    required = ["db_url", "wallet_address", "secret_key"]
    if SETTINGS.signed_in is None:
        required.append("password_hash")
    missing = [
        f"{prefix}{ENV_VARS[name]}" for name in required if not getattr(SETTINGS, name)
    ]
    if missing:
        raise ValueError(f"Crypto scanner needs these settings: {', '.join(missing)}")
    refresh_networks()
    await init_scanner_db()
    jobs.start_jobs()
    print(
        f"🚀 Crypto scanner running "
        f"(Trending {MODE_NAMES[current_mode('trending')]}"
        + (", for this run" if forced_mode() is not None else "")
        + ")"
    )


async def stop_scanner() -> None:
    """Stop the scanner's timers and close its connections."""
    await jobs.stop_jobs()
    await close_w3()
    await close_db()
