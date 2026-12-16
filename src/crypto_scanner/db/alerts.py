"""The alerts the scanner sends, kept for the Health page as one row of
scanner_settings, newest first."""

from datetime import datetime, timezone
from typing import Any

from ..settings import ACCESS
from .access import access_save

KEEP = 50


async def alert_add(text: str, links: list[tuple[str, str]] | None = None) -> None:
    kept = ACCESS["alerts"]
    row = {
        "id": max((a["id"] for a in kept), default=0) + 1,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "text": text,
        "links": [list(link) for link in links or []],
    }
    await access_save("alerts", [row, *kept][:KEEP])


def alerts_get(limit: int = 50) -> list[dict[str, Any]]:
    return [
        {**a, "sent_at": datetime.fromisoformat(a["sent_at"])}
        for a in ACCESS["alerts"][:limit]
    ]


async def alerts_clear(alert_id: int | None = None) -> None:
    """Remove one alert, or every one."""
    kept = ACCESS["alerts"]
    await access_save(
        "alerts", [] if alert_id is None else [a for a in kept if a["id"] != alert_id]
    )
