"""The owner's devices, fingerprint keys and notification sign-ups, kept as rows of
scanner_settings, for when the scanner has its own login."""

import json
from typing import Any

from ..settings import ACCESS
from .core import db_session


async def access_save(name: str, rows: list[dict[str, Any]]) -> None:
    async with db_session() as cur:
        await cur.execute(
            "INSERT INTO scanner_settings (name, value) VALUES (%s, %s) AS new "
            "ON DUPLICATE KEY UPDATE value = new.value",
            (name, json.dumps(rows)),
        )
    ACCESS[name] = rows
