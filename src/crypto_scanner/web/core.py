"""What every website page shares: request keys, signatures and pages."""

import hashlib
import hmac

from aiohttp import web

from .. import jobs
from .pages import page

SESSION_COOKIE = "crypto_scanner_session"
SESSION_DAYS = 30
LOGIN_MAX_AGE = 86400
HOME = web.AppKey("home", str)
TOKEN = web.RequestKey("form_token", str)
OPEN_PATHS = ("/login",)


def bot_token() -> str:
    """The token of the bot the scanner runs on, its own or the host's."""
    bot = jobs.application.bot if jobs.application is not None else None
    return bot.token if bot is not None else ""


def signature(text: str) -> str:
    """A signature only this server can make, for session cookies and form tokens."""
    key = hashlib.sha256(f"crypto-scanner-web:{bot_token()}".encode()).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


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
        ),
        content_type="text/html",
        status=status,
    )
