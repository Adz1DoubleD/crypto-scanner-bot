"""The website's pages: positions (Live and Watch) and the tokens the
Token Monitor checked."""

import html
import json
from typing import Any

from aiohttp import web

from .charts import bars
from .constants import PAIR_LABELS, PAIR_STATUS, STATUS_LABELS
from .core import HOME, ask_button, respond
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
from .w3.tools import dex_name

POSITION_GROUPS = {
    "live": ("Live", "Real positions, bought with your wallet."),
    "watch": (
        "Watch",
        "Not real money: what the monitor would have bought on Watch, followed as "
        "if it had. Returns leave out gas and fees.",
    ),
}
POSITION_STATUSES = {
    "monitoring": "Open",
    "completed": "Sold",
    "removed": "Removed",
    "paper": "Watch pick, open",
    "paper-closed": "Watch pick, closed",
    "paper-removed": "Watch pick, removed",
}
PAIR_FILTERS = {
    "": ("All", ()),
    "passed": ("Passed", ("watched", "monitoring", "completed")),
    "rejected": ("Rejected", tuple(PAIR_STATUS)),
}


async def positions(request: web.Request) -> web.Response:
    """Positions, open or closed, in two groups: Live (real money) and Watch
    (what Watch mode would have bought)."""
    home = request.app[HOME]
    group = request.query.get("group", "live")
    group = group if group in POSITION_GROUPS else "live"
    show = "closed" if request.query.get("show") == "closed" else "open"
    watch = group != "live"
    statuses = {
        (False, "open"): ("monitoring",),
        (False, "closed"): ("completed", "removed"),
        (True, "open"): ("paper",),
        (True, "closed"): ("paper-closed", "paper-removed"),
    }[(watch, show)]
    found = await positions_list(statuses)
    if show == "closed":
        found.sort(key=lambda p: p["last_updated"], reverse=True)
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
            "<div class='card wide'><table><tr><th>Token</th>"
            f"<th>{'Opened' if show == 'open' else 'Closed'}</th>"
            "<th class='num'>P&L</th>"
            + ("" if watch else "<th class='num'>ETH in / out</th>")
            + "</tr>"
        )
        for p in found:
            pnl = float(p["pnl_percent"] or 0)
            spent, back = p["eth_spent"], p["eth_received"]
            when = format_timestamp(
                p["tracked_at"] if show == "open" else p["last_updated"]
            )
            body += (
                f"<tr><td><a href='{home}positions/{p['id']}'>"
                f"${html.escape(p['symbol'] or '?')}</a></td>"
                f"<td title='{when[0]}'>{when[1]}</td>"
                f"<td class='num {'up' if pnl >= 0 else 'down'}'>{pnl:+.1f}%</td>"
                + (
                    ""
                    if watch
                    else "<td class='num'>"
                    + (f"{float(spent):.4f}" if spent is not None else "–")
                    + " / "
                    + (f"{float(back):.4f}" if back is not None else "–")
                    + "</td>"
                )
                + "</tr>"
            )
        body += "</table></div>"
        if len(found) == 500:
            body += "<p class='muted'>Showing the newest 500.</p>"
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
    paper = p["status"].startswith("paper")
    back = "watch" if paper else "live"
    prev_id, next_id = await get_neighbours(
        row_id,
        "positions",
        statuses=("paper", "paper-closed", "paper-removed")
        if paper
        else ("monitoring", "completed", "removed"),
    )

    def eth(v: Any) -> str:
        return f"{float(v):.8f} ETH" if v is not None else "–"

    signals = json.loads(p.get("entry_signals") or "{}")

    rows = [
        ("Status", POSITION_STATUSES.get(p["status"], p["status"])),
        ("Network", p["network"] or "Base"),
        (
            "Exchange",
            "Uniswap V4"
            if p["pool_key"]
            else await dex_name(conf, p["pair_address"]) or "Unknown",
        ),
        (
            "P&L",
            f"{float(p['pnl_percent'] or 0):+.2f}%",
        ),
        ("Peak", f"{float(p['peak_pnl_percent'] or 0):+.2f}%"),
        ("Liquidity drift", f"{float(p['liq_drift_percent'] or 0):+.2f}%"),
        ("Spent", eth(p["eth_spent"])),
        ("Returned", eth(p["eth_received"])),
        *(
            [("Half sold for", eth(p["half_eth"]))]
            if p.get("half_eth") is not None and p["status"] in ("monitoring", "paper")
            else []
        ),
        ("Entry price", eth(p["entry_price_eth"])),
        ("Current price", eth(p["current_price_eth"])),
        ("Entry liquidity", eth(p["entry_liq_eth"])),
        ("Current liquidity", eth(p["current_liq_eth"])),
        ("Security", f"{p['entry_sec_status']} → {p['current_sec_status']}"),
        ("Renounced", "Yes" if p["is_renounced"] else "No"),
        (
            "Tax",
            f"Buy {float(p['buy_tax']) * 100:.4g}% / "
            f"Sell {float(p['sell_tax']) * 100:.4g}%"
            if p["buy_tax"] is not None and p["sell_tax"] is not None
            else "Unknown",
        ),
        (
            "Picked on",
            f"5m {signals['change_m5']:+.1f}% · 1h {signals['change_h1']:+.1f}% · "
            f"24h {signals['change_h24']:+.1f}% · "
            f"1h volume ${signals['volume_h1']:,.0f} · "
            f"1h buys {signals['buys_h1']} / sells {signals['sells_h1']} · "
            f"Liquidity ${signals['liq_usd']:,.0f} · FDV ${signals['fdv_usd']:,.0f}"
            if signals
            else "Not recorded",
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
                "It stops being followed and is left out of the Watch results."
                if paper
                else "It stops being followed and is left out of the Live results. "
                "Tokens in the wallet are not sold.",
                danger=True,
                small=False,
            )
            if p["status"] in ("monitoring", "paper")
            else ""
        )
        + f"{nav}</div></div>",
    )


async def tokens(request: web.Request) -> web.Response:
    """The tokens the Token Monitor checked, newest first, filtered by
    whether they passed, and why tokens get rejected."""
    home = request.app[HOME]
    status = request.query.get("status", "")
    status = status if status in PAIR_FILTERS else ""
    found = await tokens_list(PAIR_FILTERS[status][1])
    reasons = await tokens_get_rejection_counts()
    tabs = (
        "<div class='tabs'>"
        + "".join(
            f"<a href='{home}tokens" + (f"?status={key}" if key else "") + "'"
            f"{' class=on' if key == status else ''}>{label}</a>"
            for key, (label, _) in PAIR_FILTERS.items()
        )
        + "</div>"
    )
    chart_card = (
        "<div class='card'><h3>Why Tokens Were Rejected</h3>"
        + bars([(PAIR_LABELS.get(s, s), c) for s, c in reasons.items() if c])
        + "<p class='muted'>Every rejected token still in the database.</p></div>"
        if any(reasons.values())
        else ""
    )
    if not found:
        table = "<div class='card muted'>No tokens here.</div>"
    else:
        table = (
            "<div class='card wide'><table><tr><th>Token</th>"
            "<th>Status</th><th>Checked</th></tr>"
            + "".join(
                f"<tr><td><a href='{home}tokens/{p['id']}'>"
                f"${html.escape(p['symbol'] or '?')}</a></td>"
                f"<td>{html.escape(STATUS_LABELS.get(p['status'], p['status']))}</td>"
                f"<td title='{format_timestamp(p['found_at'])[0]}'>"
                f"{format_timestamp(p['found_at'])[1]}</td></tr>"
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
            STATUS_LABELS.get(p["status"], p["status"]),
        ),
        ("Network", p["network"] or "Base"),
        ("Last checked", " · ".join(format_timestamp(p["found_at"]))),
    ]
    picks = await positions_list(
        (
            "monitoring",
            "completed",
            "removed",
            "paper",
            "paper-closed",
            "paper-removed",
        ),
        address=p["target_address"],
    )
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
        + (
            "<h3>Positions</h3><table>"
            + "".join(
                f"<tr><td><a href='{home}positions/{x['id']}'>#{x['id']}</a></td>"
                f"<td>{POSITION_STATUSES.get(x['status'], x['status'])}</td>"
                f"<td class='num {'up' if float(x['pnl_percent'] or 0) >= 0 else 'down'}'>"
                f"{float(x['pnl_percent'] or 0):+.1f}%</td></tr>"
                for x in picks
            )
            + "</table>"
            if picks
            else ""
        )
        + f"<a class='button quiet' href='{html.escape(explorer + p['target_address'])}' "
        f"rel='noopener noreferrer' target='_blank'>{icon('link')}Token Explorer</a>"
        f"<a class='button quiet' href='{html.escape(conf['dex'] + (p['pair_address'] or ''))}' "
        f"rel='noopener noreferrer' target='_blank'>{icon('chart')}Chart</a>"
        "<div class='actions'>" + f"{nav}</div></div>",
    )
