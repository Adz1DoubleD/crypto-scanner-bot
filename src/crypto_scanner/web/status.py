"""The health check with the recent alerts, and the wallet's balances for the
Overview."""

import html

from aiohttp import web

from ..db.alerts import alerts_clear as clear_alerts
from ..db.alerts import alerts_get
from ..health import scanner_health
from ..helpers import format_timestamp
from ..networks import NETWORKS
from ..settings import SETTINGS
from ..w3.tools import wallet_balances
from .core import HOME, ask_button, respond
from .pages import heading, icon, message


async def health(request: web.Request) -> web.Response:
    """The scanner's health check."""
    report = await scanner_health()
    alerts = report["alerts"]
    top = (
        "<div class='card alert'><h3>"
        + icon("alert", "warn")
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
    sent = await alerts_get(20)
    recent = (
        "".join(
            "<div class='card'><p class='muted'>"
            + " · ".join(format_timestamp(row["sent_at"]))
            + f"</p>{message(row['text'])}"
            + "".join(
                f"<a class='button quiet small' href='{html.escape(url)}' "
                f"rel='noopener noreferrer' target='_blank'>{html.escape(label)}</a>"
                for label, url in row["links"]
            )
            + "</div>"
            for row in sent
        )
        + ask_button(
            request,
            "alerts/clear",
            "Clear Alerts",
            "Clear the recent alerts?",
            "Clear",
            "Removes every alert from this list. Problems still being found come "
            "back at the next health check.",
            danger=True,
            small=False,
        )
        if sent
        else "<div class='card muted'>No alerts. Failed buys and health problems "
        "show here, and on your phone, as they happen.</div>"
    )
    return respond(
        request,
        "Health",
        heading("health", "Health")
        + (
            "<div class='card note'>Alerts cleared.</div>"
            if request.query.get("cleared")
            else ""
        )
        + f"{top}{dashboard}<div class='grid'>{sections}</div>"
        + heading("alerts", "Recent Alerts", 2).replace("<h2", "<h2 id='alerts'", 1)
        + recent,
    )


async def alerts_clear(request: web.Request) -> web.Response:
    """Empty the Recent Alerts list."""
    await clear_alerts()
    raise web.HTTPFound(f"{request.app[HOME]}health?cleared=1#alerts")


async def balances() -> str:
    """The wallet's ETH on each network, as the Overview's Balances section."""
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
    return (
        heading("balances", "Balances", 2) + "<div class='card wide'><table>"
        "<tr><th>Network</th><th class='num'>ETH</th><th class='num'>USD</th><th></th></tr>"
        f"{rows}<tr><td><b>Total</b></td><td class='num'><b>{total:.4f} ETH</b></td>"
        f"<td class='num'><b>${total * eth_usd:.2f}</b></td><td></td></tr></table>"
        + (
            f"<p class='muted'>{delta:+.2f}% in the last 24 hours</p>"
            if delta is not None
            else ""
        )
        + "</div>"
    )
