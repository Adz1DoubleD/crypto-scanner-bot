"""The website's pages: positions (Live, Watch and v4 Beta) and pairs."""

import html
from typing import Any

from aiohttp import web

from .charts import bars
from .constants import PAIR_LABELS, PAIR_STATUS, STATUS_LABELS
from .core import HOME, ask_button, form, respond
from .db.core import get_neighbours
from .db.tokens import (
    positions_list,
    tokens_get_by_id,
    tokens_get_rejection_counts,
    tokens_list,
)
from .helpers import format_timestamp
from .networks import NETWORKS
from .pages import heading, icon
from .settings import OPTIONS

SOURCES = {"new": "New", "trending": "Trending", "v4": "v4 Beta"}
POSITION_GROUPS = {
    "live": ("Live", "Real positions, bought with your wallet."),
    "watch": (
        "Watch",
        "Not real money: what the New and Trending Token Monitors would have "
        "bought on Watch, followed as if they had.",
    ),
    "beta": (
        "v4 Beta",
        "Test picks from new Uniswap v4 pools, followed as if bought. Beta: they're "
        "checked and followed, but buying on v4 isn't built yet.",
    ),
}
PAIR_FILTERS = {
    "": ("All", ()),
    "waiting": ("Waiting", ("pending", "awaiting")),
    "passed": ("Passed", ("watched", "monitoring", "completed")),
    "rejected": ("Rejected", tuple(PAIR_STATUS)),
}
TOKEN_SOURCES = {
    "": ("New & Trending", ("new", "trending")),
    "new": ("New", ("new",)),
    "trending": ("Trending", ("trending",)),
    "v4": ("v4 Beta", ("v4",)),
}


async def positions(request: web.Request) -> web.Response:
    """Positions, open or closed, in three groups: Live (real money), Watch
    (what Watch mode would have bought) and v4 Beta (v4 test picks)."""
    home = request.app[HOME]
    group = request.query.get("group", "live")
    group = group if group in POSITION_GROUPS else "live"
    show = "closed" if request.query.get("show") == "closed" else "open"
    watch = group != "live"
    statuses = {
        (False, "open"): ("monitoring",),
        (False, "closed"): ("completed",),
        (True, "open"): ("paper",),
        (True, "closed"): ("paper-closed",),
    }[(watch, show)]
    found = [
        p
        for p in await positions_list(statuses)
        if not watch or (p["source"] == "v4") == (group == "beta")
    ]
    groups = "".join(
        f"<a href='{home}positions?group={g}&show={show}'"
        f"{' class=on' if g == group else ''}>{label}</a>"
        for g, (label, _) in POSITION_GROUPS.items()
    )
    tabs = "".join(
        f"<a href='{home}positions?group={group}&show={s}'"
        f"{' class=on' if s == show else ''}>{label}</a>"
        for s, label in (("open", "Open"), ("closed", "Closed"))
    )
    intro = f"<p class='muted'>{POSITION_GROUPS[group][1]}</p>"
    if not found:
        body = f"<div class='card muted'>No {show} {'picks' if watch else 'positions'}.</div>"
    else:
        body = (
            "<div class='card wide'><table><tr><th>#</th><th>Token</th>"
            + ("<th>Found by</th>" if group != "beta" else "")
            + "<th>Opened</th><th>Updated</th><th class='num'>P&L</th>"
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
                + (
                    f"<td>{SOURCES.get(p['source'], '')}</td>"
                    if group != "beta"
                    else ""
                )
                + f"<td>{format_timestamp(p['tracked_at'])[0]}</td>"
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
    if found and not watch and show == "open":
        body += (
            "<div class='card'><div class='row'><span class='grow'>Sell Everything"
            "<span class='sub'>Every open position, at the market price</span></span>"
            + ask_button(
                request,
                "positions/sell-all",
                "Sell All",
                f"Sell all {len(found)} open position{'s' * (len(found) != 1)}?",
                "Sell All",
                "Each one is sold now at the market price.",
            )
            + "</div></div>"
        )
    return respond(
        request,
        "Positions",
        heading("positions", "Positions")
        + f"<div class='tabs'>{groups}</div>{intro}<div class='tabs'>{tabs}</div>{body}",
    )


async def position(request: web.Request) -> web.Response:
    """One position or Watch pick in full, with its explorer and chart links."""
    home = request.app[HOME]
    row_id = int(request.match_info["id"])
    p = await tokens_get_by_id(row_id, "positions")
    if not p:
        return respond(
            request,
            "Not found",
            "<h1>Not Found</h1><div class='card'>That position has been cleared.</div>",
            404,
        )
    conf = NETWORKS.get(p["network"] or "Base", NETWORKS["Base"])
    explorer = conf["scan"].replace("/tx/", "/address/")
    prev_id, next_id = await get_neighbours(row_id, "positions")
    paper = p["status"].startswith("paper")
    back = ("beta" if p.get("pool_key") else "watch") if paper else "live"

    def eth(v: Any) -> str:
        return f"{float(v):.8f} ETH" if v is not None else "–"

    rows = [
        ("Status", p["status"].replace("-", " ").capitalize()),
        ("Network", p["network"] or "Base"),
        ("Uniswap", "v4" if p["pool_key"] else "v2 / v3"),
        (
            "P&L",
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
        ("Token Explorer", f"{explorer}{p['target_address']}"),
        ("Chart", f"{conf['dex']}{p['pair_address']}"),
    ] + [
        (label, f"{conf['scan']}{p[key]}")
        for label, key in (
            ("Buy Transaction", "buy_tx"),
            ("Sell Transaction", "sell_tx"),
        )
        if p[key]
    ]
    nav = "".join(
        f"<a class='button quiet' href='{home}positions/{i}'>{label}</a>"
        for i, label in (
            (prev_id, icon("prev") + "Prev"),
            (
                next_id,
                "Next" + icon("next").replace("class='icon'", "class='icon after'"),
            ),
        )
        if i
    )
    return respond(
        request,
        f"${p['symbol'] or '?'}",
        f"<p class='muted'><a href='{home}positions?group={back}'>"
        f"{icon('prev')}{POSITION_GROUPS[back][0]}</a></p>"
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
            f" target='_blank'>{icon('chart' if label == 'Chart' else 'link')}{label}</a>"
            for label, url in links
        )
        + "<div class='actions'>"
        + (
            ask_button(
                request,
                f"positions/{row_id}/sell",
                "Sell",
                f"Sell ${p['symbol'] or '?'}?",
                "Sell",
                "All of it is sold now at the market price.",
                small=False,
            )
            if p["status"] == "monitoring"
            else ""
        )
        + (
            ask_button(
                request,
                f"positions/{row_id}/remove",
                "Remove",
                f"Remove ${p['symbol'] or '?'}?",
                "Remove",
                "It's marked as completed and stops being watched. Tokens in the "
                "wallet are not sold.",
                danger=True,
                small=False,
            )
            if p["status"] in ("monitoring", "paper")
            else ""
        )
        + f"{nav}</div></div>",
    )


async def tokens(request: web.Request) -> web.Response:
    """The newest pairs, filtered by status and monitor, and why pairs get rejected."""
    home = request.app[HOME]
    status = request.query.get("status", "")
    status = status if status in PAIR_FILTERS else ""
    source = request.query.get("source", "")
    source = source if source in TOKEN_SOURCES else ""
    sources = TOKEN_SOURCES[source][1]
    found = await tokens_list(PAIR_FILTERS[status][1], sources)
    reasons = await tokens_get_rejection_counts(sources)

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
            for key, (label, _) in TOKEN_SOURCES.items()
        )
        + "</div>"
    )
    chart_card = (
        "<div class='card'><h3>Why Tokens Were Rejected</h3>"
        + bars([(PAIR_LABELS.get(s, s), c) for s, c in reasons.items() if c])
        + f"<p class='muted'>Every rejected {TOKEN_SOURCES[source][0]} token still "
        "in the database.</p></div>"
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
    return respond(
        request, "Tokens", heading("tokens", "Tokens") + f"{tabs}{chart_card}{table}"
    )


async def pair(request: web.Request) -> web.Response:
    """One pair in full, with its explorer and chart links."""
    home = request.app[HOME]
    row_id = int(request.match_info["id"])
    p = await tokens_get_by_id(row_id, "tokens")
    if not p:
        return respond(
            request,
            "Not found",
            "<h1>Not Found</h1><div class='card'>That token has been cleared.</div>",
            404,
        )
    conf = NETWORKS.get(p["network"] or "Base", NETWORKS["Base"])
    explorer = conf["scan"].replace("/tx/", "/address/")
    prev_id, next_id = await get_neighbours(row_id, "tokens")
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
        for i, label in (
            (prev_id, icon("prev") + "Prev"),
            (
                next_id,
                "Next" + icon("next").replace("class='icon'", "class='icon after'"),
            ),
        )
        if i
    )
    return respond(
        request,
        f"${p['symbol'] or '?'}",
        f"<p class='muted'><a href='{home}tokens'>{icon('prev')}Tokens</a></p>"
        f"<h1>${html.escape(p['symbol'] or '?')} #{row_id}</h1><div class='card'><table>"
        + "".join(
            f"<tr><td>{label}</td><td>{html.escape(value)}</td></tr>"
            for label, value in rows
        )
        + f"<tr><td>Token</td><td><code>{html.escape(p['target_address'])}</code></td></tr>"
        f"<tr><td>Pool</td><td><code>{html.escape(p['pair_address'] or '')}</code></td></tr>"
        "</table>"
        f"<a class='button quiet' href='{html.escape(explorer + p['target_address'])}' "
        f"rel='noopener noreferrer' target='_blank'>{icon('link')}Token Explorer</a>"
        f"<a class='button quiet' href='{html.escape(conf['dex'] + (p['pair_address'] or ''))}' "
        f"rel='noopener noreferrer' target='_blank'>{icon('chart')}Chart</a>"
        "<div class='actions'>"
        + (
            form(request, f"tokens/{row_id}/preview", "", "Preview Buy").replace(
                "<button type='submit'>", "<button type='submit' class='ghost'>"
            )
            + ask_button(
                request,
                f"tokens/{row_id}/buy",
                "Buy",
                f"Buy ${p['symbol'] or '?'}?",
                "Buy",
                f"It spends {OPTIONS['buy_amount_eth']:g} ETH from your wallet now, "
                "after the usual checks.",
                small=False,
            )
            if p["source"] != "v4" and p["status"] != "completed"
            else ""
        )
        + (
            ask_button(
                request,
                f"tokens/{row_id}/remove",
                "Remove",
                f"Remove ${p['symbol'] or '?'}?",
                "Remove",
                "It's marked as completed and stops being watched.",
                danger=True,
                small=False,
            )
            if p["status"] != "completed"
            else ""
        )
        + f"{nav}</div></div>",
    )
