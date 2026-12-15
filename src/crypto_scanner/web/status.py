"""The health check and the wallet's balances."""

import html

from aiohttp import web

from ..health import scanner_health
from ..networks import NETWORKS
from ..settings import SETTINGS
from ..w3.tools import wallet_balances
from .core import respond
from .pages import heading, icon, message


async def health(request: web.Request) -> web.Response:
    """The scanner's health check."""
    report = await scanner_health()
    alerts = report["alerts"]
    top = (
        "<div class='card alert'><h3>"
        + icon("alert", "bad")
        + "Needs a Look</h3>"
        + message("\n".join(f"• {a}" for a in alerts))
        + "</div>"
        if alerts
        else f"<div class='card note'>{icon('check', 'good')}All OK</div>"
    )
    dashboard = (
        f"<a class='button quiet' href='{html.escape(SETTINGS.db_dashboard_url)}' "
        f"rel='noopener noreferrer' target='_blank'>{icon('database')}Open Database "
        "Dashboard</a>"
        if report.get("db_problem") and SETTINGS.db_dashboard_url
        else ""
    )
    sections = "".join(
        f"<div class='card text'>{message(part)}</div>"
        for part in report["text"].split("\n\n")
    )
    return respond(
        request,
        "Health",
        heading("health", "Health")
        + f"{top}{dashboard}<div class='grid'>{sections}</div>",
    )


async def balances(request: web.Request) -> web.Response:
    """The wallet's ETH on each network."""
    wallet = await wallet_balances()
    eth_usd, total, delta = wallet["eth_usd"], wallet["total"], wallet["delta"]
    rows = "".join(
        f"<tr><td>{html.escape(name)}</td>"
        + (
            f"<td class='num'>{eth:.4f} ETH</td><td class='num'>${eth * eth_usd:.2f}</td>"
            if eth is not None
            else f"<td class='num'>{icon('alert', 'warn')}Connection error</td><td></td>"
        )
        + f"<td><a href='{html.escape(NETWORKS[name]['scan'].replace('/tx/', ''))}/address/"
        f"{html.escape(SETTINGS.wallet_address or '')}' rel='noopener noreferrer' "
        "target='_blank'>View</a></td></tr>"
        for name, eth in wallet["networks"]
    )
    return respond(
        request,
        "Balances",
        heading("balances", "Balances") + "<div class='card wide'><table>"
        "<tr><th>Network</th><th class='num'>ETH</th><th class='num'>USD</th><th></th></tr>"
        f"{rows}<tr><td><b>Total</b></td><td class='num'><b>{total:.4f} ETH</b></td>"
        f"<td class='num'><b>${total * eth_usd:.2f}</b></td><td></td></tr></table>"
        + (
            f"<p class='muted'>{delta:+.2f}% in the last 24 hours</p>"
            if delta is not None
            else ""
        )
        + "</div>",
    )
