"""The scanner dashboard as a website, behind Log in with Telegram, for its owner."""

from aiohttp import web

from . import auth, views
from .core import HOME


def add_web_routes(app: web.Application, prefix: str = "/scanner") -> None:
    """Add the scanner's website to a host's aiohttp app, under prefix.

    Only the owner can log in. Link the bot the scanner runs on to the site's
    domain with BotFather's /setdomain first.
    """
    prefix = "/" + prefix.strip("/")
    site = web.Application(middlewares=[auth.signed_in])
    site[HOME] = prefix + "/"
    site.router.add_get("/", views.overview)
    site.router.add_get("/login", auth.login)
    site.router.add_post("/logout", auth.logout)
    site.router.add_get("/positions", views.positions)
    site.router.add_get("/watch", views.positions)
    site.router.add_get(r"/positions/{id:\d+}", views.position)
    site.router.add_get("/tokens", views.tokens)
    site.router.add_get(r"/tokens/{id:\d+}", views.pair)
    site.router.add_get("/health", views.health)
    site.router.add_get("/balances", views.balances)
    site.on_response_prepare.append(auth.headers)

    async def to_home(request: web.Request) -> web.Response:
        raise web.HTTPFound(prefix + "/")

    app.router.add_get(prefix, to_home)
    app.add_subapp(prefix, site)
