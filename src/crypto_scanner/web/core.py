"""What every website page shares: request keys, signatures and pages."""

import hashlib
import hmac
import html

from aiohttp import web

from ..push import public_key
from ..settings import ACCESS, SETTINGS
from .pages import page

SESSION_COOKIE = "crypto_scanner_session"
SESSION_DAYS = 30
HOME = web.AppKey("home", str)
TOKEN = web.RequestKey("form_token", str)
DEVICE = web.RequestKey("device", dict)
OPEN_PATHS = (
    "/login",
    "/passkey/login/options",
    "/passkey/login",
    "/sw.js",
    "/manifest.webmanifest",
    "/icon.svg",
)


def signature(text: str) -> str:
    """A signature only this server can make, for session cookies and form tokens."""
    key = hashlib.sha256(f"crypto-scanner-web:{SETTINGS.secret_key}".encode()).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def form(request: web.Request, action: str, fields: str, button: str) -> str:
    """A POST form with its anti-forgery token and a submit button."""
    return (
        f"<form method='post' action='{request.app[HOME]}{action}'>"
        f"<input type='hidden' name='csrf' value='{request[TOKEN]}'>"
        f"{fields}<button type='submit'>{button}</button></form>"
    )


def ask_button(
    request: web.Request,
    action: str,
    label: str,
    ask: str,
    yes: str,
    detail: str = "",
    danger: bool = False,
    fields: str = "",
    small: bool = True,
    quiet: bool = False,
) -> str:
    """A button that asks first in a popup; red only when it deletes. Small in a
    row, full size for a page's own actions, quiet for a lesser one."""
    style = " ".join(
        name
        for name, wanted in (("small", small), ("danger", danger), ("quiet", quiet))
        if wanted
    )
    return (
        form(request, action, fields, label)
        .replace(
            "<form ",
            f"<form data-confirm='{html.escape(ask)}' data-yes='{html.escape(yes)}' "
            + (f"data-detail='{html.escape(detail)}' " if detail else "")
            + ("" if danger else "data-safe "),
            1,
        )
        .replace("<button type='submit'>", f"<button type='submit' class='{style}'>")
    )


def respond(
    request: web.Request, title: str, body: str, status: int = 200
) -> web.Response:
    """A whole page, with the menu when signed in."""
    home = request.app[HOME]
    return web.Response(
        text=page(
            title,
            body,
            home,
            path=request.path[len(home) :] if request.path.startswith(home) else "",
            token=request.get(TOKEN, ""),
            own_login=SETTINGS.signed_in is None,
            device_state={
                "token": request.get(TOKEN, ""),
                "home": home,
                "key": public_key(SETTINGS.push_key),
                "finger": "1"
                if any(
                    k.get("device") == request[DEVICE]["id"] for k in ACCESS["passkeys"]
                )
                else "",
                "push": "1"
                if any(
                    p.get("device") == request[DEVICE]["id"] for p in ACCESS["phones"]
                )
                else "",
            }
            if request.get(DEVICE)
            else None,
            host=(SETTINGS.home_url, SETTINGS.home_name or "Home")
            if SETTINGS.home_url
            else None,
        ),
        content_type="text/html",
        status=status,
    )
