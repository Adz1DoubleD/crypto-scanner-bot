"""The alerts the scanner sends, kept for the Health page."""

import json
from typing import Any

from .core import db_session

KEEP = 200


async def alert_add(text: str, links: list[tuple[str, str]] | None = None) -> None:
    async with db_session() as cur:
        await cur.execute(
            "INSERT INTO scanner_alerts (text, links) VALUES (%s, %s)",
            (text, json.dumps(links) if links else None),
        )
        await cur.execute(
            "DELETE FROM scanner_alerts WHERE id <= "
            "(SELECT id FROM (SELECT id FROM scanner_alerts ORDER BY id DESC "
            "LIMIT 1 OFFSET %s) AS old)",
            (KEEP,),
        )


async def alerts_get(limit: int = 50) -> list[dict[str, Any]]:
    async with db_session() as cur:
        await cur.execute(
            "SELECT id, sent_at, text, links FROM scanner_alerts "
            "ORDER BY id DESC LIMIT %s",
            (limit,),
        )
        rows = list(await cur.fetchall() or [])
    for row in rows:
        row["links"] = json.loads(row["links"]) if row["links"] else []
    return rows


async def alerts_clear(alert_id: int | None = None) -> None:
    """Remove one alert, or every one."""
    async with db_session() as cur:
        if alert_id is None:
            await cur.execute("DELETE FROM scanner_alerts")
        else:
            await cur.execute("DELETE FROM scanner_alerts WHERE id = %s", (alert_id,))
