"""The Overview: balances, results so far, the monitor, what runs next, stats
and charts."""

import asyncio
import html
from typing import Any

from aiohttp import web

from . import controls, jobs
from .charts import chart
from .constants import STATS_PERIODS
from .core import HOME, respond
from .db.tokens import positions_list, tokens_get_stats
from .helpers import format_timestamp
from .pages import heading
from .settings import MODE_LIVE, MODE_NAMES, MODE_OFF, MODE_WATCH, OPTIONS, current_mode
from .status import balances
from .trading.token_monitor import MONITOR_RUN
from .w3.tools import fetch_eth_usd_price, wallet_balances


async def crypto_today() -> list[str | tuple[str, str]]:
    """A short summary for a host's daily briefing, as lines of plain text, or
    (text, "warn") for one that needs a look: the wallet's balance always, and
    while a monitor is on, what's open and the last 24 hours."""
    wallet = await wallet_balances()
    total, eth_usd, delta = wallet["total"], wallet["eth_usd"], wallet["delta"]
    lines: list[str | tuple[str, str]] = [
        f"Wallet {total:.4f} ETH (${total * eth_usd:.2f})"
        + (
            f", {delta:+.2f}% since {wallet['since']}"
            if delta is not None and wallet["since"]
            else ""
        )
    ]
    lines += [
        (f"Couldn't read the wallet on {name}", "warn")
        for name, eth in wallet["networks"]
        if eth is None
    ]
    mode = current_mode()
    if mode == MODE_OFF:
        return lines
    stats, *_ = await tokens_get_stats(days=1)
    lines.append(
        f"Token Monitor: {MODE_NAMES[mode]} · {stats['active_positions']} open"
        + (f", {stats['watch_open']} Watch picks open" if stats["watch_open"] else "")
    )
    if mode == MODE_LIVE and (stats["bought"] or stats["closed"]):
        pnl = stats["eth_pnl"]
        lines.append(
            f"Live, last 24 hours: {stats['bought']} bought, "
            f"{stats['closed']} sold"
            + (
                f", P&L {pnl:+.8f} ETH"
                + (
                    f" ({'-' if pnl < 0 else '+'}${abs(pnl * eth_usd):.2f})"
                    if eth_usd
                    else ""
                )
                if stats["eth_counted"]
                else ""
            )
        )
    if mode == MODE_WATCH and stats["would_closed"]:
        lines.append(
            f"Watch, last 24 hours: {stats['would_closed']} closed, avg return "
            f"{stats['would_avg']:+.1f}%"
        )
    return lines


async def overview(request: web.Request) -> web.Response:
    """The wallet's balances, stats for a period, the P&L charts and
    what runs next."""
    wallet = asyncio.create_task(balances())
    home = request.app[HOME]
    chosen = request.query.get("days", "1")
    days = int(chosen) if chosen in ("0", "1", "7", "30") else 1
    stats, last_buy, last_sell = await tokens_get_stats(days=days)
    closed = sorted(
        await positions_list(("completed", "paper-closed"), days=days),
        key=lambda p: p["last_updated"],
    )
    eth_usd = await fetch_eth_usd_price() if stats["eth_counted"] else 0
    mode = current_mode()
    show_live, show_watch = mode != MODE_WATCH, mode != MODE_LIVE

    live_rows: list[tuple[str, Any]] = [
        ("Live", None),
        ("Bought", stats["bought"]),
        ("Sold", stats["closed"]),
        ("Avg return", f"{stats['avg_pnl']:+.2f}%" if stats["closed"] else "–"),
        (
            "Win rate",
            f"{stats['wins'] / stats['closed'] * 100:.0f}% ({stats['wins']}/{stats['closed']})"
            if stats["closed"]
            else "–",
        ),
        (
            "P&L",
            f"{stats['eth_pnl']:+.8f} ETH"
            + (
                f" ({'-' if stats['eth_pnl'] < 0 else '+'}${abs(stats['eth_pnl'] * eth_usd):.2f})"
                if eth_usd
                else ""
            )
            + (
                f", {stats['eth_counted']} of {stats['closed']} sales"
                if stats["eth_counted"] < stats["closed"]
                else ""
            )
            if stats["eth_counted"]
            else "–",
        ),
    ]
    watch_rows: list[tuple[str, Any]] = [
        ("Watch", None),
        ("Picks", stats["picks"]),
        (
            "Avg return",
            f"{stats['would_avg']:+.2f}% ({stats['would_wins']}/{stats['would_closed']} up)"
            if stats["would_closed"]
            else "–",
        ),
    ]
    rows: list[tuple[str, Any]] = [
        ("Checked", stats["checked"]),
        ("Rejected", stats["rejected"]),
        *(live_rows if show_live else []),
        *(watch_rows if show_watch else []),
    ]
    table = (
        "<div class='card wide'><table>"
        + "".join(
            f"<tr class='group'><th colspan='2'>{html.escape(label)}</th></tr>"
            if value is None
            else f"<tr><td>{label}</td><td class='num'>{html.escape(str(value))}</td></tr>"
            for label, value in rows
        )
        + "</table></div>"
        + "<p class='muted'>"
        + " ".join(
            ["Live is real money."] * show_live
            + ["Watch is what Watch mode would have done, leaving out gas and fees."]
            * show_watch
        )
        + "</p>"
    )

    sold = [p for p in closed if show_live and p["status"] == "completed"]
    counted = [
        p for p in sold if p["eth_spent"] is not None and p["eth_received"] is not None
    ]
    paper = [p for p in closed if show_watch and p["status"] == "paper-closed"]
    charts = ""
    running = 0.0
    points = []
    for p in counted:
        running += float(p["eth_received"]) - float(p["eth_spent"])
        points.append(
            (
                f"${p['symbol'] or '?'} #{p['id']} · "
                f"{float(p['eth_received']) - float(p['eth_spent']):+.6f} ETH · "
                f"total {running:+.6f} ETH · {format_timestamp(p['last_updated'])[0]}",
                running,
            )
        )
    for title, items, group, kind, link in (
        ("Live: Running P&L (ETH)", points, counted, "line", "positions?show=closed"),
        (
            "Live: Return per Sale (%)",
            [
                (
                    f"${p['symbol'] or '?'} #{p['id']} · {float(p['pnl_percent']):+.1f}% · "
                    f"{format_timestamp(p['last_updated'])[0]}",
                    float(p["pnl_percent"]),
                )
                for p in sold
            ],
            sold,
            "columns",
            "positions?show=closed",
        ),
        (
            "Watch: Return per Pick (%)",
            [
                (
                    f"${p['symbol'] or '?'} #{p['id']} · "
                    f"{float(p['pnl_percent']):+.1f}% · "
                    f"{format_timestamp(p['last_updated'])[0]}",
                    float(p["pnl_percent"]),
                )
                for p in paper
            ],
            paper,
            "columns",
            "positions?group=watch&show=closed",
        ),
    ):
        if not items:
            continue
        charts += (
            f"<div class='card'><h3>{html.escape(title)}</h3>"
            + chart(
                items,
                kind,
                (
                    format_timestamp(group[0]["last_updated"])[0],
                    format_timestamp(group[-1]["last_updated"])[0],
                ),
            )
            + f"<p class='muted'><a href='{home}{link}'>See them as a table</a></p></div>"
        )
    if not charts:
        charts = (
            f"<div class='card muted'>Nothing sold or closed in the last "
            f"{STATS_PERIODS[days]}, so there's nothing to chart yet.</div>"
            if days
            else "<div class='card muted'>Nothing sold or closed yet.</div>"
        )

    activity = [
        (
            "Open positions",
            str(stats["active_positions"])
            + (f" · {stats['watch_open']} Watch picks" if stats["watch_open"] else ""),
        ),
        (
            "Last buy",
            format_timestamp(last_buy["found_at"])[1] if last_buy else "Never",
        ),
        (
            "Last sell",
            format_timestamp(last_sell["found_at"])[1] if last_sell else "Never",
        ),
        (
            "Last scan",
            format_timestamp(MONITOR_RUN["at"])[1]
            if MONITOR_RUN.get("at")
            else "Not since start-up",
        ),
    ] + [
        (name, f"Next at {when}, in {wait}" if wait else when)
        for name in ("Token Monitor", "Sell Monitor")
        for when, wait in [jobs.job_status(name)]
        if when != "Off"
        and (name != "Sell Monitor" or stats["active_positions"] or stats["watch_open"])
    ]
    tabs = "".join(
        f"<a href='{home}?days={d}#stats'{' class=on' if d == days else ''}>{label}</a>"
        for d, label in STATS_PERIODS.items()
    )
    modes = await controls.monitors(request)
    ever = stats if days == 0 else (await tokens_get_stats(days=0))[0]
    results = ""
    cards = [
        card
        for card, shown in (
            (("Live", "closed", "avg_pnl"), show_live),
            (("Watch", "would_closed", "would_avg"), show_watch),
        )
        if shown
    ]
    for title, count, avg in cards:
        done, made = ever[count], ever[avg]
        results += (
            f"<div class='card'><h3>{title}</h3>"
            + (
                f"<div class='result {'up' if made >= 0 else 'down'}'>{made:+.1f}%</div>"
                f"<p class='muted'>Avg return, {done} closed</p>"
                if done
                else "<p class='muted'>Nothing closed yet.</p>"
            )
            + "</div>"
        )
    return respond(
        request,
        "Crypto Scanner",
        heading("overview", "Overview")
        + await wallet
        + heading("chart", "Results So Far", 2)
        + f"<div class='grid {'two' if len(cards) == 2 else 'one'}'>{results}</div>"
        + (
            f"<p class='muted'>Closed positions are kept for {keep} days, so results "
            f"cover the last {keep} days.</p>"
            if (keep := int(OPTIONS.get("keep_days") or 0))
            else ""
        )
        + modes
        + heading("clock", "Activity", 2)
        + "<div class='card'><table>"
        + "".join(
            f"<tr><td>{label}</td><td class='num'>{html.escape(value)}</td></tr>"
            for label, value in activity
        )
        + "</table></div>"
        + heading("overview", "Stats", 2).replace("<h2", "<h2 id='stats'", 1)
        + f"<div class='tabs'>{tabs}</div>{table}"
        + heading("chart", "Charts", 2)
        + charts,
    )
