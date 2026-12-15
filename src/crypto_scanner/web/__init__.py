"""The scanner as a website for its owner: behind its own password, or behind the
host's login when a host runs it."""

from aiohttp import web

from . import auth, controls, status, views
from .core import HOME


def add_web_routes(app: web.Application, prefix: str = "/scanner") -> None:
    """Add the scanner's website to a host's aiohttp app, under prefix."""
    prefix = "/" + prefix.strip("/")
    site = web.Application(middlewares=[auth.signed_in])
    site[HOME] = prefix + "/"
    site.router.add_get("/", views.overview)
    site.router.add_get("/login", auth.login)
    site.router.add_post("/login", auth.login)
    site.router.add_post("/logout", auth.logout)
    site.router.add_get("/positions", views.positions)
    site.router.add_post("/positions/sell-all", controls.sell_all)
    site.router.add_get("/watch", views.positions)
    site.router.add_get(r"/positions/{id:\d+}", views.position)
    site.router.add_post(r"/positions/{id:\d+}/sell", controls.sell)
    site.router.add_get("/tokens", views.tokens)
    site.router.add_get(r"/tokens/{id:\d+}", views.pair)
    site.router.add_post(r"/tokens/{id:\d+}/{how:buy|preview}", controls.buy)
    site.router.add_post(r"/{table:tokens|positions}/{id:\d+}/remove", controls.remove)
    site.router.add_get("/alerts", controls.alerts)
    site.router.add_get("/settings", controls.settings)
    site.router.add_post("/settings", controls.settings)
    site.router.add_post("/clear/{what}", controls.clear)
    site.router.add_get("/export/{name:tokens|positions}", controls.export)
    site.router.add_get("/health", status.health)
    site.router.add_get("/balances", status.balances)
    site.on_response_prepare.append(auth.headers)

    async def to_home(request: web.Request) -> web.Response:
        raise web.HTTPFound(prefix + "/")

    app.router.add_get(prefix, to_home)
    app.add_subapp(prefix, site)
