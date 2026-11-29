"""The website's pages: overview, positions, watch picks, pairs, health and balances."""

import html
from typing import Any

from aiohttp import web

from .. import jobs
from ..constants import PAIR_LABELS, PAIR_STATUS, STATS_PERIODS, STATUS_LABELS
from ..db.core import get_neighbours
from ..db.pairs import (
    pairs_get_by_id,
    pairs_get_rejection_counts,
    pairs_get_stats,
    pairs_list,
    positions_list,
)
from ..health import scanner_health
from ..helpers import format_timestamp
from ..networks import NETWORKS
from ..settings import MODE_NAMES, MONITORS, SETTINGS, current_mode
from ..w3.tools import fetch_eth_usd_price, wallet_balances
from .charts import bars, chart
from .core import HOME, respond
from .pages import markdown

SOURCES = {"pairs": "🆕 New Tokens", "strat": "🧭 Strategy", "v4": "🦄 New Tokens v4"}
PAIR_FILTERS = {
    "": ("All", ()),
    "waiting": ("Waiting", ("pending", "awaiting")),
    "watched": ("Would buy", ("watched",)),
    "bought": ("Bought", ("monitoring", "completed")),
    "rejected": ("Rejected", tuple(PAIR_STATUS)),
}


async def overview(request: web.Request) -> web.Response:
    """Stats per monitor for a period, the P&L charts and what runs next."""
    home = request.app[HOME]
    chosen = request.query.get("days", "1")
    days = int(chosen) if chosen in ("0", "1", "7", "30") else 1
    stats, last_buy, last_sell, last_scan = await pairs_get_stats(days=days)
    closed = sorted(
        await positions_list(("completed", "paper-closed"), days=days),
        key=lambda p: p["last_updated"],
    )
    monitors = {
        "new_tokens": ("🆕 New Tokens", stats["monitors"]["new_tokens"]),
        "strategy": ("🧭 Strategy", stats["monitors"]["strategy"]),
    }
    columns = list(monitors.values())
    if all(m["found"] or m["bought"] for _, m in columns):
        columns.append(("📊 Total", stats["combined"]))
    eth_usd = (
        await fetch_eth_usd_price() if any(m["eth_counted"] for _, m in columns) else 0
    )

    rows: list[tuple[str, Any]] = [
        ("Found", lambda m: m["found"]),
        ("Rejected", lambda m: m["rejected"]),
        ("Would buy", lambda m: m["watched"]),
        ("Bought", lambda m: m["bought"]),
        ("Sold", lambda m: m["closed"]),
        (
            "Avg return",
            lambda m: f"{m['avg_pnl']:+.2f}%" if m["closed"] else "–",
        ),
        (
            "Win rate",
            lambda m: (
                f"{m['wins'] / m['closed'] * 100:.0f}% ({m['wins']}/{m['closed']})"
                if m["closed"]
                else "–"
            ),
        ),
        (
            "Would have made",
            lambda m: (
                f"{m['would_avg']:+.2f}% ({m['would_wins']}/{m['would_closed']} up)"
                if m["would_closed"]
                else "–"
            ),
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
        ),
    ]
    table = (
        "<div class='card wide'><table><tr><th></th>"
        + "".join(f"<th class='num'>{html.escape(t)}</th>" for t, _ in columns)
        + "</tr>"
        + "".join(
            f"<tr><td>{label}</td>"
            + "".join(
                f"<td class='num'>{html.escape(str(show(m)))}</td>" for _, m in columns
            )
            + "</tr>"
            for label, show in rows
        )
        + "</table></div>"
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
        ("Running P&L (ETH)", points, counted, "line", "positions?show=closed"),
        (
            "Return per sale (%)",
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
            "Watch picks: would have made (%)",
            [
                (
                    f"${p['symbol'] or '?'} #{p['id']} · {SOURCES.get(p['source'], '')} · "
                    f"{float(p['pnl_percent']):+.1f}% · "
                    f"{format_timestamp(p['last_updated'])[0]}",
                    float(p["pnl_percent"]),
                )
                for p in paper
            ],
            paper,
            "columns",
            "watch?show=closed",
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
        ("Monitoring", str(stats.get("active_positions", 0))),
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
        (f"Next {name}", "{} ({})".format(*jobs.job_status(jobs.application, name)))
        for name in ("New Tokens Monitor", "Strategy Monitor", "Sell Monitor")
        if name != "Sell Monitor" or stats.get("active_positions")
    ]
    tabs = "".join(
        f"<a href='{home}?days={d}'{' class=on' if d == days else ''}>{label}</a>"
        for d, label in STATS_PERIODS.items()
    )
    modes = "".join(
        f"<div class='card'><h3>{monitors[m][0]}</h3>{MODE_NAMES[current_mode(m)]}</div>"
        for m in MONITORS
    )
    return respond(
        request,
        "Crypto Scanner",
        f"<h1>Overview</h1><div class='grid'>{modes}</div><h2>Stats</h2>"
        f"<div class='tabs'>{tabs}</div>{table}<h2>Charts</h2>{charts}"
        "<h2>Activity</h2><div class='card'><table>"
        + "".join(
            f"<tr><td>{label}</td><td class='num'>{html.escape(value)}</td></tr>"
            for label, value in activity
        )
        + "</table></div>",
    )


async def positions(request: web.Request) -> web.Response:
    """Real positions, or Watch picks, open or closed, as a table."""
    home = request.app[HOME]
    watch = request.path.rstrip("/").endswith("/watch")
    section = "watch" if watch else "positions"
    show = "closed" if request.query.get("show") == "closed" else "open"
    statuses = {
        (False, "open"): ("monitoring",),
        (False, "closed"): ("completed",),
        (True, "open"): ("paper",),
        (True, "closed"): ("paper-closed",),
    }[(watch, show)]
    found = await positions_list(statuses)
    tabs = "".join(
        f"<a href='{home}{section}?show={s}'{' class=on' if s == show else ''}>{label}</a>"
        for s, label in (("open", "Open"), ("closed", "Closed"))
    )
    title = "👀 Watch Picks" if watch else "📁 Positions"
    intro = (
        "<p class='muted'>Pretend positions: what the scanner would have bought in "
        "Watch mode, followed as if it had.</p>"
        if watch
        else ""
    )
    if not found:
        body = f"<div class='card muted'>No {show} {'picks' if watch else 'positions'}.</div>"
    else:
        body = (
            "<div class='card wide'><table><tr><th>#</th><th>Token</th><th>Found by</th>"
            "<th>Opened</th><th>Updated</th><th class='num'>P&L</th>"
            "<th class='num'>Peak</th>"
            + ("" if watch else "<th class='num'>ETH in / out</th>")
            + "</tr>"
        )
        for p in found:
            pnl = float(p["pnl_percent"] or 0)
            spent, back = p["eth_spent"], p["eth_received"]
            body += (
                f"<tr><td>{p['id']}</td><td><a href='{home}positions/{p['id']}'>"
                f"${html.escape(p['symbol'] or '?')}</a></td>"
                f"<td>{SOURCES.get(p['source'], '')}</td>"
                f"<td>{format_timestamp(p['tracked_at'])[0]}</td>"
                f"<td>{format_timestamp(p['last_updated'])[1]}</td>"
                f"<td class='num {'up' if pnl >= 0 else 'down'}'>{pnl:+.1f}%</td>"
                f"<td class='num'>{float(p['peak_pnl_percent'] or 0):+.1f}%</td>"
                + (
                    ""
                    if watch
                    else "<td class='num'>"
                    + (f"{float(spent):.5f}" if spent is not None else "–")
                    + " / "
                    + (f"{float(back):.5f}" if back is not None else "–")
                    + "</td>"
                )
                + "</tr>"
            )
        body += "</table></div>"
    return respond(
        request,
        title.split(" ", 1)[1],
        f"<h1>{title}</h1>{intro}<div class='tabs'>{tabs}</div>{body}",
    )


async def position(request: web.Request) -> web.Response:
    """One position or Watch pick in full, with its explorer and chart links."""
    home = request.app[HOME]
    row_id = int(request.match_info["id"])
    p = await pairs_get_by_id(row_id, "positions")
    if not p:
        return respond(
            request,
            "Not found",
            "<h1>Not found</h1><div class='card'>That position has been cleared.</div>",
            404,
        )
    conf = NETWORKS.get(p["network"] or "Base", NETWORKS["Base"])
    explorer = conf["scan"].replace("/tx/", "/address/")
    prev_id, next_id = await get_neighbours(row_id, "positions")
    paper = p["status"].startswith("paper")

    def eth(v: Any) -> str:
        return f"{float(v):.8f} ETH" if v is not None else "–"

    rows = [
        ("Status", p["status"].replace("-", " ").capitalize()),
        ("Network", p["network"] or "Base"),
        ("Uniswap", "v4" if p["pool_key"] else "v2 / v3"),
        (
            "Would have made" if paper else "P&L",
            f"{float(p['pnl_percent'] or 0):+.2f}%",
        ),
        ("Peak", f"{float(p['peak_pnl_percent'] or 0):+.2f}%"),
        ("Liquidity drift", f"{float(p['liq_drift_percent'] or 0):+.2f}%"),
        ("Spent", eth(p["eth_spent"])),
        ("Returned", eth(p["eth_received"])),
        ("Entry price", eth(p["entry_price_eth"])),
        ("Current price", eth(p["current_price_eth"])),
        ("Entry liquidity", eth(p["entry_liq_eth"])),
        ("Current liquidity", eth(p["current_liq_eth"])),
        ("Security", f"{p['entry_sec_status']} → {p['current_sec_status']}"),
        ("Renounced", "Yes" if p["is_renounced"] else "No"),
        (
            "Tax",
            f"Buy {float(p['buy_tax']):.0%} / Sell {float(p['sell_tax']):.0%}"
            if p["buy_tax"] is not None and p["sell_tax"] is not None
            else "Unknown",
        ),
        ("Opened", " · ".join(format_timestamp(p["tracked_at"]))),
        ("Updated", " · ".join(format_timestamp(p["last_updated"]))),
    ]
    links = [
        ("🌍 Token Explorer", f"{explorer}{p['target_address']}"),
        ("📊 Chart", f"{conf['dex']}{p['pair_address']}"),
    ] + [
        (label, f"{conf['scan']}{p[key]}")
        for label, key in (("🧾 Buy", "buy_tx"), ("🧾 Sell", "sell_tx"))
        if p[key]
    ]
    nav = "".join(
        f"<a class='button quiet' href='{home}positions/{i}'>{label}</a>"
        for i, label in ((prev_id, "◀ Prev"), (next_id, "Next ▶"))
        if i
    )
    return respond(
        request,
        f"${p['symbol'] or '?'}",
        f"<p class='muted'><a href='{home}{'watch' if paper else 'positions'}'>"
        f"{'👀 Watch Picks' if paper else '📁 Positions'}</a></p>"
        f"<h1>${html.escape(p['symbol'] or '?')} #{row_id}</h1>"
        "<div class='card'><table>"
        + "".join(
            f"<tr><td>{label}</td><td>{html.escape(value)}</td></tr>"
            for label, value in rows
        )
        + f"<tr><td>Token</td><td><code>{html.escape(p['target_address'])}</code></td></tr>"
        "</table>"
        + "".join(
            f"<a class='button quiet' href='{html.escape(url)}' rel='noopener noreferrer'"
            f" target='_blank'>{label}</a>"
            for label, url in links
        )
        + f"</div><div class='actions'>{nav}</div>",
    )


async def pairs(request: web.Request) -> web.Response:
    """The newest pairs, filtered by status and monitor, and why pairs get rejected."""
    home = request.app[HOME]
    status = request.query.get("status", "")
    status = status if status in PAIR_FILTERS else ""
    source = request.query.get("source", "")
    source = source if source in SOURCES else ""
    found = await pairs_list(PAIR_FILTERS[status][1], source or None)
    reasons = await pairs_get_rejection_counts()

    def link(s: str, src: str) -> str:
        query = "&".join(f"{k}={v}" for k, v in (("status", s), ("source", src)) if v)
        return f"{home}tokens" + (f"?{query}" if query else "")

    tabs = (
        "<div class='tabs'>"
        + "".join(
            f"<a href='{link(key, source)}'{' class=on' if key == status else ''}>{label}</a>"
            for key, (label, _) in PAIR_FILTERS.items()
        )
        + "</div><div class='tabs'>"
        + "".join(
            f"<a href='{link(status, key)}'{' class=on' if key == source else ''}>{label}</a>"
            for key, label in (("", "Every monitor"), *SOURCES.items())
        )
        + "</div>"
    )
    chart_card = (
        "<div class='card'><h3>Why tokens were rejected</h3>"
        + bars([(PAIR_LABELS.get(s, s), c) for s, c in reasons.items() if c])
        + "<p class='muted'>Every rejected token still in the database.</p></div>"
        if any(reasons.values())
        else ""
    )
    if not found:
        table = "<div class='card muted'>No tokens here.</div>"
    else:
        table = (
            "<div class='card wide'><table><tr><th>#</th><th>Token</th>"
            "<th>Found by</th><th>Status</th><th>Found</th></tr>"
            + "".join(
                f"<tr><td>{p['id']}</td><td><a href='{home}tokens/{p['id']}'>"
                f"${html.escape(p['symbol'] or '?')}</a></td>"
                f"<td>{SOURCES.get(p['source'], '')}</td>"
                f"<td>{html.escape(STATUS_LABELS.get(p['status'], p['status']))}</td>"
                f"<td>{format_timestamp(p['found_at'])[1]}</td></tr>"
                for p in found
            )
            + "</table></div>"
            + (
                "<p class='muted'>Showing the newest 200.</p>"
                if len(found) == 200
                else ""
            )
        )
    return respond(request, "Tokens", f"<h1>🎯 Tokens</h1>{tabs}{chart_card}{table}")


async def pair(request: web.Request) -> web.Response:
    """One pair in full, with its explorer and chart links."""
    home = request.app[HOME]
    row_id = int(request.match_info["id"])
    p = await pairs_get_by_id(row_id, "pairs")
    if not p:
        return respond(
            request,
            "Not found",
            "<h1>Not found</h1><div class='card'>That token has been cleared.</div>",
            404,
        )
    conf = NETWORKS.get(p["network"] or "Base", NETWORKS["Base"])
    explorer = conf["scan"].replace("/tx/", "/address/")
    prev_id, next_id = await get_neighbours(row_id, "pairs")
    rows = [
        (
            "Status",
            STATUS_LABELS.get(p["status"], p["status"])
            + (f" ({p['retry_count']} retries)" if p["retry_count"] else ""),
        ),
        ("Found by", SOURCES.get(p["source"], p["source"])),
        ("Network", p["network"] or "Base"),
        ("Found", " · ".join(format_timestamp(p["found_at"]))),
        ("Checked", "Yes" if p["audit_done"] else "Not yet"),
    ]
    nav = "".join(
        f"<a class='button quiet' href='{home}tokens/{i}'>{label}</a>"
        for i, label in ((prev_id, "◀ Prev"), (next_id, "Next ▶"))
        if i
    )
    return respond(
        request,
        f"${p['symbol'] or '?'}",
        f"<p class='muted'><a href='{home}tokens'>🎯 Tokens</a></p>"
        f"<h1>${html.escape(p['symbol'] or '?')} #{row_id}</h1><div class='card'><table>"
        + "".join(
            f"<tr><td>{label}</td><td>{html.escape(value)}</td></tr>"
            for label, value in rows
        )
        + f"<tr><td>Token</td><td><code>{html.escape(p['target_address'])}</code></td></tr>"
        f"<tr><td>Pool</td><td><code>{html.escape(p['pair_address'] or '')}</code></td></tr>"
        "</table>"
        f"<a class='button quiet' href='{html.escape(explorer + p['target_address'])}' "
        "rel='noopener noreferrer' target='_blank'>🌍 Token Explorer</a>"
        f"<a class='button quiet' href='{html.escape(conf['dex'] + (p['pair_address'] or ''))}' "
        "rel='noopener noreferrer' target='_blank'>📊 Chart</a>"
        f"</div><div class='actions'>{nav}</div>",
    )


async def health(request: web.Request) -> web.Response:
    """The same health check as the bot's 🩺 Health."""
    report = await scanner_health()
    alerts = report["alerts"]
    top = (
        "<div class='card alert'><h3>🚨 Needs a look</h3>"
        + "".join(f"<div>• {markdown(a)}</div>" for a in alerts)
        + "</div>"
        if alerts
        else "<div class='card note'>💚 All OK</div>"
    )
    dashboard = (
        f"<a class='button quiet' href='{html.escape(SETTINGS.db_dashboard_url)}' "
        "rel='noopener noreferrer' target='_blank'>🔧 Open database dashboard</a>"
        if report.get("db_problem") and SETTINGS.db_dashboard_url
        else ""
    )
    sections = "".join(
        f"<div class='card text'>{markdown(part)}</div>"
        for part in report["text"].split("\n\n")
    )
    return respond(
        request,
        "Health",
        f"<h1>🩺 Health</h1>{top}{dashboard}<div class='grid'>{sections}</div>",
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
            else "<td class='num'>⚠️ Connection error</td><td></td>"
        )
        + f"<td><a href='{html.escape(NETWORKS[name]['scan'].replace('/tx/', ''))}/address/"
        f"{html.escape(SETTINGS.wallet_address or '')}' rel='noopener noreferrer' "
        "target='_blank'>View</a></td></tr>"
        for name, eth in wallet["networks"]
    )
    return respond(
        request,
        "Balances",
        "<h1>₿ Balances</h1><div class='card wide'><table>"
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
