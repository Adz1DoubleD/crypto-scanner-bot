"""Phone notifications when the scanner runs on its own: each alert is pushed to
the devices that allowed them, signed with the PUSH_KEY setting (a VAPID
private key). Without it nothing is pushed. Inside a host, alerts go to the
host's notify instead."""

import asyncio
import base64
import json
import logging
from functools import cache

import aiohttp
import sentry_sdk
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush_async

from .db.access import access_save
from .settings import ACCESS, SETTINGS

logger = logging.getLogger(__name__)
ALERTS = {"path": "/scanner/health#alerts"}


@cache
def public_key(private: str | None) -> str:
    """The key a device needs to allow notifications, or "" without PUSH_KEY."""
    if not private:
        return ""
    point = Vapid02.from_string(private).public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(point).rstrip(b"=").decode()


def new_key() -> str:
    """A fresh private key for the PUSH_KEY setting."""
    vapid = Vapid02()
    vapid.generate_keys()
    number = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    return base64.urlsafe_b64encode(number).rstrip(b"=").decode()


async def send(text: str) -> None:
    """Push an alert to every device that allowed notifications. The first line
    is its title and the rest its body; a tap opens the Alerts page. Devices
    that have gone are forgotten."""
    if not SETTINGS.push_key or not ACCESS["phones"]:
        return
    title, _, rest = text.strip().partition("\n")
    body = " ".join(line.strip() for line in rest.splitlines() if line.strip())
    data = json.dumps(
        {"title": title, "body": body[:160], "url": ALERTS["path"], "tag": title[:40]},
        ensure_ascii=False,
    )
    gone: list[str] = []

    async def one(phone: dict) -> None:
        try:
            await webpush_async(
                {"endpoint": phone["endpoint"], "keys": phone["keys"]},
                data,
                vapid_private_key=SETTINGS.push_key,
                vapid_claims={"sub": "mailto:noreply@example.com"},
                ttl=86400,
                timeout=10,
            )
        except WebPushException as e:
            if e.response is not None and e.response.status in (404, 410):
                gone.append(phone["endpoint"])
            elif e.response is not None and (
                e.response.status == 429 or e.response.status >= 500
            ):
                logger.warning("[Push] service busy (%s)", e.response.status)
            else:
                sentry_sdk.capture_exception(e)
        except (aiohttp.ClientError, TimeoutError) as e:
            logger.warning("[Push] no answer (%s)", type(e).__name__)
        except Exception as e:
            sentry_sdk.capture_exception(e)

    await asyncio.gather(*(one(p) for p in ACCESS["phones"]))
    if gone:
        await access_save(
            "phones", [p for p in ACCESS["phones"] if p["endpoint"] not in gone]
        )
