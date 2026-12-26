"""Each login is a device, so one can be logged out on its own, and the My
Devices section of Settings: the scanner's own, or a link to the host's."""

import hmac
import html
import secrets
import time
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import web

from .core import (
    DEVICE,
    HOME,
    SESSION_COOKIE,
    SESSION_DAYS,
    ask_button,
    form,
    signature,
)
from .db.access import access_save
from .pages import heading
from .settings import ACCESS, SETTINGS

DEVICE_COOKIE = "crypto_scanner_device"
SYSTEMS = (
    ("iPhone", "iPhone"),
    ("iPad", "iPad"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS", "Mac"),
    ("CrOS", "Chromebook"),
    ("Linux", "Linux"),
)
BROWSERS = (
    ("EdgA", "Edge"),
    ("Edg/", "Edge"),
    ("SamsungBrowser", "Samsung Internet"),
    ("Firefox", "Firefox"),
    ("FxiOS", "Firefox"),
    ("CriOS", "Chrome"),
    ("Chrome", "Chrome"),
    ("Safari", "Safari"),
)


def device_name(agent: str) -> str:
    """A plain name for the device, from what the browser says it is."""
    system = next((n for w, n in SYSTEMS if w in agent), "Device")
    browser = next((n for w, n in BROWSERS if w in agent), "")
    return f"{system} · {browser}" if browser else system


def read(request: web.Request) -> dict[str, Any] | None:
    """The device this session cookie belongs to, or None when it isn't a
    current login."""
    parts = (request.cookies.get(SESSION_COOKIE) or "").split(".")
    if len(parts) != 5 or parts[0] != "owner" or not parts[3].isdigit():
        return None
    body = ".".join(parts[:4])
    if int(parts[3]) < time.time() or not hmac.compare_digest(
        signature(body), parts[4]
    ):
        return None
    return next(
        (
            d
            for d in ACCESS["devices"]
            if d.get("id") == parts[1] and d.get("session") == parts[2]
        ),
        None,
    )


async def start(
    request: web.Request, response: web.StreamResponse, device: str = ""
) -> None:
    """Log this device in: reuse its entry if it had one, or add it."""
    known = {d["id"]: d for d in ACCESS["devices"]}
    if device not in known:
        kept, _, signed = (request.cookies.get(DEVICE_COOKIE) or "").partition(".")
        device = (
            kept
            if kept in known
            and hmac.compare_digest(signed, signature(f"device:{kept}"))
            else ""
        )
    today = datetime.now(ZoneInfo(SETTINGS.timezone)).date().isoformat()
    nonce = secrets.token_urlsafe(9)
    if device:
        rows = [
            {**d, "session": nonce, "used": today} if d["id"] == device else d
            for d in known.values()
        ]
    else:
        device = secrets.token_urlsafe(9)
        rows = [
            *known.values(),
            {
                "id": device,
                "name": device_name(request.headers.get("User-Agent", "")),
                "added": today,
                "used": today,
                "session": nonce,
            },
        ]
    await access_save("devices", rows)
    body = f"owner.{device}.{nonce}.{int(time.time()) + SESSION_DAYS * 86400}"
    secure = request.headers.get("X-Forwarded-Proto", request.scheme) == "https"
    for cookie, value, days in (
        (SESSION_COOKIE, f"{body}.{signature(body)}", SESSION_DAYS),
        (DEVICE_COOKIE, f"{device}.{signature(f'device:{device}')}", 400),
    ):
        response.set_cookie(
            cookie,
            value,
            max_age=days * 86400,
            path=request.app[HOME],
            httponly=True,
            secure=secure,
            samesite="Lax",
        )


async def end(device: str) -> None:
    """Log this device out, keeping it on the list for next time."""
    await access_save(
        "devices",
        [
            {k: v for k, v in d.items() if k != "session"} if d["id"] == device else d
            for d in ACCESS["devices"]
        ],
    )


async def seen(device: dict[str, Any]) -> None:
    """Note a device is being used today, at most once a day."""
    today = datetime.now(ZoneInfo(SETTINGS.timezone)).date().isoformat()
    if device.get("used") != today:
        await access_save(
            "devices",
            [
                {**d, "used": today} if d["id"] == device["id"] else d
                for d in ACCESS["devices"]
            ],
        )


def used_text(device: dict[str, Any]) -> str:
    used = str(device.get("used", ""))
    if not used:
        return ""
    when = date.fromisoformat(used)
    gap = (datetime.now(ZoneInfo(SETTINGS.timezone)).date() - when).days
    if gap <= 0:
        return "Used today"
    if gap == 1:
        return "Used yesterday"
    return f"Used {when.day} {when:%b}"


def section(request: web.Request) -> str:
    """My Devices on Settings: this device with Rename, Fingerprint Login and
    Log Out, then every other device with Log Out. Inside a host, a link to the
    host's own My Devices instead."""
    home = request.app[HOME]
    if SETTINGS.signed_in is not None:
        if not SETTINGS.devices_url:
            return ""
        name = html.escape(SETTINGS.home_name or "the host")
        return (
            heading("positions", "My Devices", 2)
            + "<div class='card'><div class='row'><span class='grow'>"
            f"My Devices and Fingerprint<span class='sub'>Managed in {name}</span>"
            f"</span><a class='button quiet small' href='"
            f"{html.escape(SETTINGS.devices_url)}'>Open</a></div></div>"
        )
    this = request.get(DEVICE) or {}
    others = [d for d in ACCESS["devices"] if d.get("id") != this.get("id")]
    finger = any(k.get("device") == this.get("id") for k in ACCESS["passkeys"])
    pushed = any(p.get("device") == this.get("id") for p in ACCESS["phones"])

    def row(label: str, sub: str, buttons: str) -> str:
        return (
            f"<div class='row'><span class='grow'>{html.escape(label)}"
            f"<span class='sub'>{html.escape(sub)}</span></span>{buttons}</div>"
        )

    return (
        heading("positions", "My Devices", 2)
        + "<div class='card'>"
        + row(
            this.get("name", "This device"),
            " · ".join(x for x in ("This device", used_text(this)) if x),
            f"<a class='button quiet small' href='{home}devices/"
            f"{html.escape(str(this.get('id', '')))}/rename' data-ask='Rename Device' "
            "data-field='Name' data-max='40' "
            f"data-value='{html.escape(str(this.get('name', '')))}' "
            "data-yes='Save'>Rename</a>",
        )
        + f"<div class='row' id='finger-row' hidden>"
        "<span class='grow'>Fingerprint "
        f"Login</span><span class='muted'>{'On' if finger else 'Off'}</span>"
        f"<button type='button' class='small{' quiet' if finger else ''}' "
        f"data-finger='{'on' if finger else ''}'>"
        f"{'Turn Off' if finger else 'Turn On'}</button></div>"
        + (
            "<div class='row' id='push-row' hidden><span class='grow'>Notifications"
            f"</span><span class='muted'>{'On' if pushed else 'Off'}</span>"
            f"<button type='button' class='small{' quiet' if pushed else ''}'>"
            f"{'Turn Off' if pushed else 'Turn On'}</button></div>"
            if SETTINGS.push_key
            else ""
        )
        + "<div class='row'><span class='grow'>Log out on this device</span>"
        + form(request, "logout", "", "Log Out").replace(
            "<button type='submit'>", "<button type='submit' class='quiet small'>"
        )
        + "</div></div>"
        + (
            "<div class='card'>"
            + "".join(
                row(
                    d.get("name", "Device"),
                    used_text(d),
                    ask_button(
                        request,
                        f"devices/{d['id']}/remove",
                        "Log Out",
                        f"Log out {d.get('name', 'Device')}?",
                        "Log Out",
                        "It's logged out straight away, and its fingerprint and "
                        "notifications are removed.",
                        quiet=True,
                    ),
                )
                for d in others
            )
            + "<div class='row'><span class='grow'>All other devices</span>"
            + ask_button(
                request,
                "devices/others/remove",
                "Log Out All",
                "Log out everywhere else?",
                "Log Out All",
                "Every device except this one is logged out, and their "
                "fingerprints and notifications are removed.",
                quiet=True,
            )
            + "</div></div>"
            if others
            else ""
        )
    )


async def remove(request: web.Request) -> web.Response:
    """Log out another device, or every device except this one, with their
    fingerprints and notifications."""
    this = (request.get(DEVICE) or {}).get("id")
    every = {d["id"] for d in ACCESS["devices"]}
    which = request.match_info["id"]
    gone = every - {this} if which == "others" else {which} & every
    await access_save("devices", [d for d in ACCESS["devices"] if d["id"] not in gone])
    for name in ("passkeys", "phones"):
        kept = [k for k in ACCESS[name] if k.get("device") not in gone]
        if kept != ACCESS[name]:
            await access_save(name, kept)
    raise web.HTTPFound(request.app[HOME] + "settings#devices")


async def rename(request: web.Request) -> web.Response:
    """Give a device your own name."""
    which = request.match_info["id"]
    if not any(d.get("id") == which for d in ACCESS["devices"]):
        raise web.HTTPNotFound()
    name = str((await request.post()).get("name", "")).strip()[:40]
    if name:
        await access_save(
            "devices",
            [{**d, "name": name} if d["id"] == which else d for d in ACCESS["devices"]],
        )
    raise web.HTTPFound(request.app[HOME] + "settings#devices")
