"""The owner's controls: Settings, Alerts, and buying, selling, removing,
clearing and exporting. Anything that spends, sells or deletes asks first."""

import csv
import html
import io
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from aiohttp import web

from . import devices, jobs
from .core import HOME, ask_button, form, respond
from .db.options import option_set
from .db.tokens import (
    clear_archive,
    tokens_get_by_id,
    tokens_get_by_status,
    tokens_mark_completed,
    tokens_reset_db,
)
from .helpers import escape_markdown
from .networks import NETWORKS
from .pages import heading, icon, message
from .settings import (
    GROUPS,
    LABELS,
    LIMITS,
    MODE_HELP,
    MODE_ICONS,
    MODE_LIVE,
    MODE_NAMES,
    MODE_OFF,
    MODE_WATCH,
    MONITORS,
    OPTIONS,
    SELLING_NOTE,
    SETTINGS,
    current_mode,
    forced_mode,
)
from .trading.monitors import run_sell_all
from .w3.tools import trade_result
from .w3.trade import execute_sell

GROUP_ICONS = {
    "trading": "coins",
    "trending": "trending",
    "selling": "down",
    "schedule": "clock",
}
CLEARS = {
    "archive": (
        "Clear the archive?",
        "Removes rejected tokens and positions closed more than 7 days ago.",
        "Clear Archive",
    ),
    "tokens": (
        "Clear all tokens?",
        "Removes every token and position, including open ones. Tokens in the "
        "wallet are not sold.",
        "Clear All Tokens",
    ),
}


def number(value: float) -> str:
    return f"{Decimal(str(value)).normalize():f}"


def result(
    request: web.Request, title: str, text: str, back: str, back_label: str
) -> web.Response:
    return respond(
        request,
        title,
        f"<h1>{html.escape(title)}</h1><div class='card'>{message(text)}</div>"
        f"<a class='button' href='{request.app[HOME]}{back}'>{back_label}</a>",
    )


async def monitors(request: web.Request) -> str:
    """The Overview's Monitor section: the Trending Token Monitor's mode, changed
    with Off, Watch and Live buttons that ask first in a popup."""
    saved = request.query.get("saved", "")
    held = len(await tokens_get_by_status("monitoring", "positions") or [])
    positions = f"{held} open position{'s' * (held != 1)}"
    note = ""
    if saved.endswith("_mode") and saved.removesuffix("_mode") in MONITORS:
        mode = current_mode(saved.removesuffix("_mode"))
        note = f"{LABELS[saved][0]}: {MODE_NAMES[mode]}. It {MODE_HELP[mode]}"
        if held:
            note += (
                f" You hold {positions}. Their stop-losses and take-profits stop "
                "until you switch it back on."
                if mode == MODE_OFF
                else f" You hold {positions}. They keep selling on your stop-loss "
                "and take-profit."
            )
    cards = ""
    for monitor in MONITORS:
        name = f"{monitor}_mode"
        label = LABELS[name][0]
        mode = current_mode(monitor)
        asks = {
            MODE_OFF: (
                f"Turn {label} Off?",
                "Turn Off",
                "It stops looking for tokens."
                + (
                    f" Your {positions} stop selling on your stop-loss and "
                    "take-profit until you switch it back on."
                    if held
                    else ""
                ),
            ),
            MODE_WATCH: (
                f"Turn {label} to Watch?",
                "Watch",
                "It finds and checks tokens and says what it would buy, but never "
                "buys.",
            ),
            MODE_LIVE: (
                f"Turn {label} to Live?",
                "Go Live",
                f"It buys up to {OPTIONS['buy_amount_eth']:g} ETH of each token, on "
                f"up to {OPTIONS['max_positions']} tokens at a time, from your "
                "wallet. Small tokens are very risky: many drop fast and some are "
                "scams. Only use money you can afford to lose.",
            ),
        }
        buttons = "".join(
            f"<button type='button' class='small on' aria-pressed='true'>"
            f"{icon(MODE_ICONS[target])}{MODE_NAMES[target]}</button>"
            if target == mode
            else ask_button(
                request,
                "settings",
                icon(MODE_ICONS[target]) + MODE_NAMES[target],
                *asks[target],
                fields=f"<input type='hidden' name='name' value='{name}'>"
                f"<input type='hidden' name='value' value='{target}'>",
            )
            for target in sorted(MODE_NAMES)
        )
        cards += (
            f"<div class='card' id='{name}'><h3>{icon(monitor)}{label}</h3>"
            f"<p class='muted'>{MODE_NAMES[mode]}: it {MODE_HELP[mode]}</p>"
            f"<div class='modes'>{buttons}</div></div>"
        )
    return (
        heading("pause", "Monitor", 2).replace("<h2", "<h2 id='monitors'", 1)
        + (f"<div class='card note'>{html.escape(note)}</div>" if note else "")
        + (
            f"<div class='card note'>{icon('pause')}This copy of the scanner is "
            f"held at {MODE_NAMES[cap]} by its setup, so the monitor doesn't go "
            f"past {MODE_NAMES[cap]} here, whatever you pick.</div>"
            if (cap := forced_mode()) is not None
            else ""
        )
        + f"{cards}<p class='muted'>{SELLING_NOTE}</p>"
    )


async def settings(request: web.Request) -> web.Response:
    """Every setting the scanner has, changed one at a time."""
    home = request.app[HOME]
    if request.method == "POST":
        sent = await request.post()
        name = str(sent.get("name", ""))
        value = str(sent.get("value", "")).replace(",", "").strip()
        monitor = name.removesuffix("_mode")
        if name.endswith("_mode") and monitor in MONITORS:
            target = int(value) if value in ("0", "1", "2") else None
            if target is None:
                raise web.HTTPBadRequest(text="That isn't a mode.")
            if target == MODE_LIVE and not SETTINGS.private_key:
                raise web.HTTPBadRequest(
                    text="Live needs the wallet's private key, and none is set."
                )
            await option_set(name, target)
            jobs.apply_modes()
            raise web.HTTPFound(f"{home}?saved={name}#monitors")
        group = str(sent.get("group", ""))
        if group not in GROUPS:
            raise web.HTTPBadRequest(text="That isn't a setting.")
        amounts = {}
        for name in GROUPS[group][1]:
            low, high = LIMITS[name]
            try:
                amount = float(str(sent.get(name, "")).replace(",", "").strip())
            except ValueError:
                amount = None
            if amount is None or amount < low or (high is not None and amount > high):
                raise web.HTTPFound(f"{home}settings?bad={name}#{group}")
            amounts[name] = amount
        for name, amount in amounts.items():
            if number(amount) == number(OPTIONS.get(name, 0)):
                continue
            kept = await option_set(name, amount)
            if name.endswith("_interval"):
                jobs.apply_interval(name, float(kept))
        raise web.HTTPFound(f"{home}settings?saved={group}#{group}")

    saved = request.query.get("saved", "")
    bad = request.query.get("bad", "")
    note = ""
    if saved in GROUPS:
        note = f"{GROUPS[saved][0]} saved."
    elif request.query.get("cleared") in CLEARS:
        cleared = CLEARS[request.query["cleared"]][2].removeprefix("Clear ")
        note = f"{cleared.capitalize()} cleared."
    elif bad in LIMITS:
        low, high = LIMITS[bad]
        label, unit = LABELS[bad]
        note = (
            f"{label} must be between {number(low)} and {number(high)}"
            if high is not None
            else f"{label} must be {number(low)} or more"
        ) + (f"{unit}." if unit in ("", "%") else f" {unit}.")

    def row(name: str) -> str:
        label, unit = LABELS[name]
        low, high = LIMITS[name]
        allowed = (
            f"{number(low)} to {number(high)}"
            if high is not None
            else f"{number(low)}+"
        )
        return (
            f"<label class='row{' bad' if name == bad else ''}' id='{name}'>"
            f"<span class='grow'>{label}"
            f"<span class='sub'>{allowed}{unit if unit in ('', '%') else f' {unit}'}"
            "</span></span>"
            f"<input name='{name}' inputmode='decimal' "
            f"value='{number(OPTIONS.get(name, 0))}'></label>"
        )

    body = heading("settings", "Settings") + (
        f"<div class='card note'>{html.escape(note)}</div>" if note else ""
    )
    for group, (title, names) in GROUPS.items():
        body += heading(GROUP_ICONS[group], title, 2) + form(
            request,
            "settings",
            f"<input type='hidden' name='group' value='{group}'>"
            + "".join(map(row, names)),
            "Save",
        ).replace("<form ", f"<form class='card' id='{group}' ", 1)
    body += devices.section(request)
    body += (
        heading("overview", "Appearance", 2)
        + "<div class='card picks'>"
        + "".join(
            f"<button type='button' data-pick='{v}' aria-pressed='false' "
            f"onclick=\"setTheme('{v}')\">{label}</button>"
            for v, label in (("light", "Light"), ("dark", "Dark"), ("auto", "Auto"))
        )
        + "</div><script>(function(){var v='auto';try{v=localStorage.getItem("
        "'theme')||'auto'}catch(e){}document.querySelectorAll('[data-pick]')"
        ".forEach(function(b){b.setAttribute('aria-pressed',b.dataset.pick===v)})"
        "})()</script>"
        + heading("data", "Data", 2)
        + "<div class='card'>"
        + "".join(
            f"<div class='row'><span class='grow'>Export {name.capitalize()}"
            f"<span class='sub'>Every {name[:-1]} as a CSV file</span></span>"
            f"<a class='button quiet small' href='{home}export/{name}'>Download</a>"
            "</div>"
            for name in ("tokens", "positions")
        )
        + "".join(
            f"<div class='row'><span class='grow'>{button}"
            f"<span class='sub'>{detail}</span></span>"
            + ask_button(request, f"clear/{what}", "Clear", ask, button, detail, True)
            + "</div>"
            for what, (ask, detail, button) in CLEARS.items()
        )
        + "</div>"
    )
    return respond(request, "Settings", body)


async def sell(request: web.Request) -> web.Response:
    """Sell all of one open position now."""
    row_id = int(request.match_info["id"])
    pos = await tokens_get_by_id(row_id, "positions")
    if pos is None or pos.get("status") != "monitoring":
        raise web.HTTPNotFound()
    conf = NETWORKS[pos.get("network") or "Base"]
    symbol = escape_markdown(pos.get("symbol") or "???")
    tx_hash, error = await execute_sell(conf, pos)
    if tx_hash:
        trade = await trade_result(
            conf, pos.get("buy_tx"), tx_hash, earlier_eth=pos.get("half_eth")
        )
        await tokens_mark_completed(
            pos["target_address"], sell_tx=tx_hash, **(trade or {})
        )
        text = f"✅ *Sold* {symbol}"
        if trade and trade["pnl"] is not None:
            text += f" (`{trade['pnl']:+.2f}%`)"
    elif error == "PENDING":
        text = (
            f"⏳ *Sell sent* for {symbol} but not confirmed yet. The position stays "
            "open, and the monitor closes it once the tokens are gone."
        )
    else:
        text = (
            f"❌ *Sell failed* for {symbol}\n`{error}`\n\nThe position stays open: "
            "try again or check it on the explorer."
        )
    return result(request, "Sell", text, f"positions/{row_id}", "Back to Position")


async def sell_all(request: web.Request) -> web.Response:
    """Sell every open position now."""
    text = await run_sell_all()
    return result(request, "Sell All", text, "positions", "Back to Positions")


async def remove(request: web.Request) -> web.Response:
    """Mark a token or position as completed, so it stops being watched."""
    table = request.match_info["table"]
    record = await tokens_get_by_id(int(request.match_info["id"]), table)
    if record is None:
        raise web.HTTPNotFound()
    await tokens_mark_completed(record["target_address"])
    raise web.HTTPFound(request.app[HOME] + table)


async def clear(request: web.Request) -> web.Response:
    """Clear the archive, or every token and position."""
    what = request.match_info["what"]
    if what not in CLEARS:
        raise web.HTTPNotFound()
    if what == "archive":
        await clear_archive()
    else:
        await tokens_reset_db()
    raise web.HTTPFound(f"{request.app[HOME]}settings?cleared={what}")


async def export(request: web.Request) -> web.Response:
    """Every token or position as a CSV file."""
    name = request.match_info["name"]
    rows = await tokens_get_by_status(None, name) or []
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    stamp = datetime.now(ZoneInfo(SETTINGS.timezone)).strftime("%Y-%m-%d")
    return web.Response(
        body=buf.getvalue().encode("utf-8-sig"),
        content_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={name}_{stamp}.csv"},
    )
