"""Logging in with Telegram, the session cookie and the checks on every request."""

import hashlib
import hmac
import html
import time
from collections.abc import Awaitable, Callable

import sentry_sdk
from aiohttp import web

from .. import jobs
from ..settings import is_owner
from .core import (
    HOME,
    LOGIN_MAX_AGE,
    OPEN_PATHS,
    SESSION_COOKIE,
    SESSION_DAYS,
    TOKEN,
    bot_token,
    respond,
    signature,
)


@web.middleware
async def signed_in(
    request: web.Request,
    handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
) -> web.StreamResponse:
    """Let through only the owner with a valid session, and only forms that carry
    their token."""
    try:
        if request.match_info.route.resource is None or any(
            request.path == request.app[HOME].rstrip("/") + p for p in OPEN_PATHS
        ):
            return await handler(request)

        session = (request.cookies.get(SESSION_COOKIE) or "").split(".")
        if not (
            len(session) == 3
            and session[0].isdigit()
            and session[1].isdigit()
            and int(session[1]) > time.time()
            and hmac.compare_digest(signature(".".join(session[:2])), session[2])
            and is_owner(session[0])
        ):
            return await login(request)

        request[TOKEN] = signature(f"form:{session[0]}:{session[1]}")
        if request.method == "POST":
            sent = (await request.post()).get("csrf", "")
            if not (
                isinstance(sent, str) and hmac.compare_digest(sent, request[TOKEN])
            ):
                raise web.HTTPForbidden(
                    text="This form has expired. Go back and try again."
                )

        return await handler(request)
    except web.HTTPException:
        raise
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return respond(
            request,
            "Something went wrong",
            "<h1>Something went wrong</h1><div class='card'>It's been logged. "
            "Please try again.</div>",
            500,
        )


async def headers(request: web.Request, response: web.StreamResponse) -> None:
    """Security headers on every response; pages aren't cached."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Cache-Control", "private, no-store")


async def login(request: web.Request) -> web.Response:
    """The Telegram login button, and the page Telegram sends people back to."""
    home = request.app[HOME]
    params = dict(request.query)
    given = params.pop("hash", "")
    refused = False
    if given:
        check = "\n".join(f"{k}={params[k]}" for k in sorted(params))
        expected = hmac.new(
            hashlib.sha256(bot_token().encode()).digest(),
            check.encode(),
            hashlib.sha256,
        ).hexdigest()
        auth_date = params.get("auth_date", "")
        if (
            bot_token()
            and hmac.compare_digest(expected, given)
            and params.get("id", "").isdigit()
            and auth_date.isdigit()
            and time.time() - int(auth_date) < LOGIN_MAX_AGE
        ):
            if not is_owner(params["id"]):
                refused = True
            else:
                value = f"{params['id']}.{int(time.time()) + SESSION_DAYS * 86400}"
                response = web.HTTPFound(home)
                response.set_cookie(
                    SESSION_COOKIE,
                    f"{value}.{signature(value)}",
                    max_age=SESSION_DAYS * 86400,
                    path=home,
                    httponly=True,
                    secure=request.headers.get("X-Forwarded-Proto", request.scheme)
                    == "https",
                    samesite="Lax",
                )
                raise response

    bot = jobs.application.bot if jobs.application is not None else None
    name = bot.username if bot is not None else ""
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    auth_url = f"{proto}://{request.host}{home}login"
    note = (
        "<p class='muted'>This dashboard is only for the scanner's owner.</p>"
        if refused
        else "<p class='muted'>That login didn't work or has expired. Please try "
        "again.</p>"
        if given
        else ""
    )
    return respond(
        request,
        "Crypto Scanner login",
        "<h1>Log in</h1><div class='card'><p>Log in with your Telegram account. "
        "Only the scanner's owner can see this dashboard.</p>"
        f"{note}"
        "<script async src='https://telegram.org/js/telegram-widget.js?22' "
        f"data-telegram-login='{html.escape(name)}' data-size='large' "
        f"data-auth-url='{html.escape(auth_url)}'></script></div>",
        403 if refused else 200,
    )


async def logout(request: web.Request) -> web.Response:
    """Forget the session."""
    response = web.HTTPFound(request.app[HOME])
    response.del_cookie(SESSION_COOKIE, path=request.app[HOME])
    raise response
