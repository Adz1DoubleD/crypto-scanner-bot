"""What every website page shares: request keys, signatures and pages."""

import hashlib
import hmac

from aiohttp import web

from ..settings import SETTINGS
from .pages import page

SESSION_COOKIE = "crypto_scanner_session"
SESSION_DAYS = 30
HOME = web.AppKey("home", str)
TOKEN = web.RequestKey("form_token", str)
OPEN_PATHS = ("/login",)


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
            host=(SETTINGS.home_url, SETTINGS.home_name or "Home")
            if SETTINGS.home_url
            else None,
        ),
        content_type="text/html",
        status=status,
    )
