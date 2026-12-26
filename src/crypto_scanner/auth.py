"""Logging in, the session cookie and the checks on every request. On its own the
scanner has a password; inside a host it uses the host's login instead."""

import asyncio
import hashlib
import hmac
import html
import inspect
import os
import time
from collections.abc import Awaitable, Callable

import sentry_sdk
from aiohttp import web

from . import devices
from .core import (
    DEVICE,
    HOME,
    OPEN_PATHS,
    SESSION_COOKIE,
    TOKEN,
    respond,
    signature,
)
from .settings import ACCESS, SETTINGS

TRIES = 5
LOCKED_FOR = 15 * 60
FORM_COOKIE = "scanner_form"
FAILS: list[float] = []


def hash_password(password: str) -> str:
    """The PASSWORD_HASH setting for a password: scrypt with a random salt."""
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt$16384$8$1${salt.hex()}${digest.hex()}"


def password_ok(password: str) -> bool:
    try:
        _, n, r, p, salt, digest = str(SETTINGS.password_hash or "").split("$")
        found = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p)
        )
        return hmac.compare_digest(found.hex(), digest)
    except ValueError:
        return False


def locked() -> bool:
    now = time.time()
    FAILS[:] = [t for t in FAILS if t > now - LOCKED_FOR]
    return len(FAILS) >= TRIES


async def host_signed_in(request: web.Request) -> bool:
    found = SETTINGS.signed_in(request)
    return bool(await found) if inspect.isawaitable(found) else bool(found)


def problem(request: web.Request, title: str, said: str, status: int) -> web.Response:
    home = request.app[HOME]
    return respond(
        request,
        title,
        f"<h1>{html.escape(title)}</h1><div class='card'>{html.escape(said)}</div>"
        f"<a class='button' href='{home}'>Go to Overview</a>"
        "<a class='button quiet' href='javascript:history.back()'>Go Back</a>",
        status,
    )


@web.middleware
async def signed_in(
    request: web.Request,
    handler: Callable[[web.Request], Awaitable[web.StreamResponse]],
) -> web.StreamResponse:
    """Let through only the owner, and only forms that carry their token."""
    try:
        home = request.app[HOME]
        if request.match_info.route.resource is None or any(
            request.path == home.rstrip("/") + p for p in OPEN_PATHS
        ):
            return await handler(request)

        fresh = ""
        if SETTINGS.signed_in is not None:
            if not await host_signed_in(request):
                raise web.HTTPFound(SETTINGS.login_url or "/login")
            key = request.cookies.get(FORM_COOKIE, "")
            if len(key) != 32:
                key = fresh = os.urandom(16).hex()
            request[TOKEN] = signature(f"form:host:{key}")
        else:
            device = devices.read(request)
            if device is None:
                return await login(request)
            await devices.seen(device)
            request[DEVICE] = device
            request[TOKEN] = signature(f"form:{device['id']}:{device['session']}")

        if request.method == "POST":
            sent = (await request.post()).get("csrf", "")
            if not (
                isinstance(sent, str) and hmac.compare_digest(sent, request[TOKEN])
            ):
                raise web.HTTPForbidden(
                    text="This form has expired. Go back and try again."
                )
        response = await handler(request)
        if fresh:
            response.set_cookie(
                FORM_COOKIE,
                fresh,
                path=home,
                httponly=True,
                secure=request.headers.get("X-Forwarded-Proto", request.scheme)
                == "https",
                samesite="Lax",
            )
        return response
    except (web.HTTPNotFound, web.HTTPMethodNotAllowed):
        return problem(
            request, "Page Not Found", "There's nothing at this address.", 404
        )
    except (web.HTTPForbidden, web.HTTPBadRequest, web.HTTPConflict) as e:
        said = e.text or ""
        if said[:3].isdigit():
            said = "That didn't work. Go back and try again."
        return problem(request, "Can't Do That", said, e.status)
    except web.HTTPException:
        raise
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return problem(
            request,
            "Something Went Wrong",
            "It's been logged. Please try again.",
            500,
        )


async def headers(request: web.Request, response: web.StreamResponse) -> None:
    """Security headers on every response; pages aren't cached."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Cache-Control", "private, no-store")


async def login(request: web.Request) -> web.Response:
    """The password page, or the host's login when the scanner runs inside one."""
    home = request.app[HOME]
    if SETTINGS.signed_in is not None:
        raise web.HTTPFound(SETTINGS.login_url or "/login")
    problem_text = ""
    if request.method == "POST" and request.path == f"{home}login":
        sent = await request.post()
        if locked():
            problem_text = "Too many wrong tries. Wait 15 minutes."
        elif await asyncio.to_thread(password_ok, str(sent.get("password", ""))[:200]):
            FAILS.clear()
            response = web.HTTPFound(home)
            await devices.start(request, response)
            raise response
        else:
            FAILS.append(time.time())
            problem_text = "That password isn't right."
    return respond(
        request,
        "Crypto Scanner login",
        "<h1>Log In</h1>"
        + (f"<div class='card alert'>{problem_text}</div>" if problem_text else "")
        + "<div class='card'>"
        + (
            "<div id='finger-box' hidden><button id='finger' type='button' "
            "class='wide'>Log In with Fingerprint</button>"
            "<p id='finger-problem' class='down' hidden></p>"
            "<p class='or muted'>or use your password</p></div>"
            if ACCESS["passkeys"]
            else ""
        )
        + f"<form method='post' action='{home}login'>"
        "<label>Password<input type='password' name='password' "
        "autocomplete='current-password' required></label>"
        "<button id='password-login' type='submit'>Log In</button></form></div>"
        + (
            "<script>(function(){var b=document.getElementById('finger'),"
            "p=document.getElementById('finger-problem');"
            "if(!window.PublicKeyCredential||!PublicKeyCredential."
            "parseRequestOptionsFromJSON)return;"
            "document.getElementById('finger-box').hidden=false;"
            "document.getElementById('password-login').className='quiet';"
            "b.addEventListener('click',function(){p.hidden=true;"
            f"fetch('{home}passkey/login/options',{{method:'POST'}})"
            ".then(function(r){return r.json()}).then(function(o){"
            "return navigator.credentials.get({publicKey:PublicKeyCredential."
            "parseRequestOptionsFromJSON(o)})}).then(function(c){"
            f"return fetch('{home}passkey/login',{{method:'POST',headers:"
            "{'Content-Type':'application/json'},body:JSON.stringify("
            "{credential:c.toJSON()})})}).then(function(r){if(!r.ok)throw 0;"
            "return r.json()}).then(function(d){location.href=d.to})"
            """.catch(function(){p.textContent="Fingerprint login didn't work. """
            """Use your password.";p.hidden=false})})})()</script>"""
            if ACCESS["passkeys"]
            else ""
        ),
    )


async def logout(request: web.Request) -> web.Response:
    """Log this device out. It stays on My Devices for next time."""
    device = request.get(DEVICE)
    if device:
        await devices.end(device["id"])
    response = web.HTTPFound(request.app[HOME])
    response.del_cookie(SESSION_COOKIE, path=request.app[HOME])
    raise response
