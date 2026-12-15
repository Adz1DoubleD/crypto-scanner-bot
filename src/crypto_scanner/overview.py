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
from .settings import MODE_NAMES, MODE_OFF, current_mode
from .status import balances
from .views import SOURCES
from .w3.tools import fetch_eth_usd_price, wallet_balances


async def crypto_today() -> list[str | tuple[str, str]]:
    """A short summary for a host's daily briefing, as lines of plain text, or
    (text, "warn") for one that needs a look: the wallet's balance always, and
    while a monitor is on, what's open and the last 24 hours."""
    wallet = await wallet_balances()
    total, eth_usd, delta = wallet["total"], wallet["eth_usd"], wallet["delta"]
    lines: list[str | tuple[str, str]] = [
        f"Wallet {total:.4f} ETH (${total * eth_usd:.2f})"
        + (f", {delta:+.2f}% in the last 24 hours" if delta is not None else "")
    ]
    lines += [
        (f"Couldn't read the wallet on {name}", "warn")
        for name, eth in wallet["networks"]
        if eth is None
    ]
    mode = current_mode("trending")
    if mode == MODE_OFF:
        return lines
    stats, *_ = await tokens_get_stats(days=1)
    trending = stats["monitors"]["trending"]
    lines.append(
        f"Trending Token Monitor: {MODE_NAMES[mode]} · {stats['active_positions']} open"
    )
    if trending["bought"] or trending["closed"]:
        lines.append(
            f"Live, last 24 hours: {trending['bought']} bought, "
            f"{trending['closed']} sold"
            + (f", P&L {trending['eth_pnl']:+.6f} ETH" if trending["closed"] else "")
        )
    if trending["would_closed"]:
        lines.append(
            f"Watch, last 24 hours: {trending['would_closed']} closed, avg return "
            f"{trending['would_avg']:+.1f}%"
        )
    return lines


async def overview(request: web.Request) -> web.Response:
    """The wallet's balances, stats per monitor for a period, the P&L charts and
    what runs next."""
    wallet = asyncio.create_task(balances())
    home = request.app[HOME]
    chosen = request.query.get("days", "1")
    days = int(chosen) if chosen in ("0", "1", "7", "30") else 1
    stats, last_buy, last_sell, last_scan = await tokens_get_stats(days=days)
    closed = sorted(
        await positions_list(("completed", "paper-closed"), days=days),
        key=lambda p: p["last_updated"],
    )
    columns = [
        (title, figures, source != "v4")
        for title, source in (
            ("Trending", "trending"),
            ("New", "new"),
            ("v4 Beta", "v4"),
        )
        for figures in [stats["monitors"][source]]
        if source == "trending"
        or any(figures[k] for k in ("found", "bought", "watched", "would_closed"))
    ]
    eth_usd = (
        await fetch_eth_usd_price()
        if any(m["eth_counted"] for _, m, _ in columns)
        else 0
    )

    rows: list[tuple[str, Any, bool]] = [
        ("Found", lambda m: m["found"], False),
        ("Rejected", lambda m: m["rejected"], False),
        ("Live", None, False),
        ("Bought", lambda m: m["bought"], True),
        ("Sold", lambda m: m["closed"], True),
        (
            "Avg return",
            lambda m: f"{m['avg_pnl']:+.2f}%" if m["closed"] else "–",
            True,
        ),
        (
            "Win rate",
            lambda m: (
                f"{m['wins'] / m['closed'] * 100:.0f}% ({m['wins']}/{m['closed']})"
                if m["closed"]
                else "–"
            ),
            True,
        ),
        (
            "P&L",
            lambda m: (
                f"{m['eth_pnl']:+.6f} ETH"
                + (
                    f" ({'-' if m['eth_pnl'] < 0 else '+'}${abs(m['eth_pnl'] * eth_usd):.2f})"
                    if eth_usd
                    else ""
                )
                if m["eth_counted"]
                else "–"
            ),
            True,
        ),
        ("Watch", None, False),
        ("Picks", lambda m: m["watched"], False),
        (
            "Avg return",
            lambda m: (
                f"{m['would_avg']:+.2f}% ({m['would_wins']}/{m['would_closed']} up)"
                if m["would_closed"]
                else "–"
            ),
            False,
        ),
    ]
    table = (
        "<div class='card wide'><table><tr><th></th>"
        + "".join(f"<th class='num'>{html.escape(t)}</th>" for t, _, _ in columns)
        + "</tr>"
        + "".join(
            f"<tr class='group'><th colspan='{len(columns) + 1}'>"
            f"{html.escape(label)}</th></tr>"
            if show is None
            else f"<tr><td>{label}</td>"
            + "".join(
                f"<td class='num'>"
                f"{html.escape(str(show(m))) if trades or not live else '–'}</td>"
                for _, m, trades in columns
            )
            + "</tr>"
            for label, show, live in rows
        )
        + "</table></div>"
        + "<p class='muted'>Live is real money. Watch is what Watch mode would have "
        "done."
        + (
            " New and v4 Beta are from before the scanner was Trending-only."
            if len(columns) > 1
            else ""
        )
        + "</p>"
    )

    sold = [p for p in closed if p["status"] == "completed"]
    counted = [
        p for p in sold if p["eth_spent"] is not None and p["eth_received"] is not None
    ]
    paper = [p for p in closed if p["status"] == "paper-closed"]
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
                    f"{SOURCES.get(p['source'], '')} · "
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
        ("Open positions", str(stats.get("active_positions", 0))),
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
            format_timestamp(last_scan["found_at"])[1] if last_scan else "Never",
        ),
    ] + [
        (name, f"Next at {when}, in {wait}" if wait else when)
        for name in ("Trending Token Monitor", "Sell Monitor")
        for when, wait in [jobs.job_status(name)]
        if when != "Off" and (name != "Sell Monitor" or stats.get("active_positions"))
    ]
    tabs = "".join(
        f"<a href='{home}?days={d}#stats'{' class=on' if d == days else ''}>{label}</a>"
        for d, label in STATS_PERIODS.items()
    )
    modes = await controls.monitors(request)
    ever = stats if days == 0 else (await tokens_get_stats(days=0))[0]
    results = ""
    trending = ever["monitors"]["trending"]
    for title, count, avg in (
        ("Live", "closed", "avg_pnl"),
        ("Watch", "would_closed", "would_avg"),
    ):
        done, made = trending[count], trending[avg]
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
        + f"<div class='grid two'>{results}</div>"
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
