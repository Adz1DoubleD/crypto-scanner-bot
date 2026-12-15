"""The owner's controls: Settings, Alerts, and buying, selling, removing,
clearing and exporting. Anything that spends, sells or deletes asks first."""

import csv
import html
import io
from datetime import datetime
from decimal import Decimal

from aiohttp import web

from .. import jobs
from ..db.alerts import alerts_get
from ..db.options import option_set
from ..db.tokens import (
    clear_archive,
    tokens_get_by_id,
    tokens_get_by_status,
    tokens_mark_completed,
    tokens_reset_db,
)
from ..helpers import escape_markdown, format_timestamp
from ..networks import NETWORKS
from ..settings import (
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
    TOGGLES,
    current_mode,
    forced_mode,
)
from ..trading.monitors import run_sell_all
from ..w3.audit import audit_pair
from ..w3.tools import trade_result
from ..w3.trade import execute_sell
from . import devices
from .core import HOME, ask_button, form, respond
from .pages import heading, icon, message

GROUP_ICONS = {
    "monitors": "alerts",
    "trading": "coins",
    "audit": "check",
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


async def alerts(request: web.Request) -> web.Response:
    """The alerts the monitors and health check sent, newest first."""
    rows = await alerts_get()
    return respond(
        request,
        "Alerts",
        heading("alerts", "Alerts")
        + (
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
                for row in rows
            )
            or "<div class='card muted'>No alerts yet. Buys, sells and health "
            "problems show here as they happen.</div>"
        ),
    )


async def monitors(request: web.Request) -> str:
    """The Overview's Monitors section: each monitor's mode, changed with Off,
    Watch and Live buttons that ask first in a popup."""
    saved = request.query.get("saved", "")
    held = len(await tokens_get_by_status("monitoring", "positions") or [])
    note = ""
    if saved.endswith("_mode") and saved.removesuffix("_mode") in MONITORS:
        mode = current_mode(saved.removesuffix("_mode"))
        note = f"{LABELS[saved][0]}: {MODE_NAMES[mode]}. It {MODE_HELP[mode]}"
        if held and all(current_mode(m) == MODE_OFF for m in MONITORS):
            note += (
                f" You hold {held} open position{'s' * (held != 1)}. With both "
                "monitors Off, their stop-losses and take-profits stop until you "
                "switch one back on."
            )
        elif held:
            note += (
                f" You hold {held} open position{'s' * (held != 1)}. They keep "
                "selling on your stop-loss and take-profit."
            )
    cards = ""
    for monitor in MONITORS:
        name = f"{monitor}_mode"
        label = LABELS[name][0]
        mode = current_mode(monitor)
        others_off = all(current_mode(m) == MODE_OFF for m in MONITORS if m != monitor)
        asks = {
            MODE_OFF: (
                f"Turn {label} Off?",
                "Turn Off",
                "It stops looking for tokens."
                + (
                    f" With both monitors Off, your {held} open "
                    f"position{'s' * (held != 1)} stop selling on your stop-loss "
                    "and take-profit."
                    if held and others_off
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
                "wallet. New tokens are extremely risky: most fail and many are "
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
        heading("pause", "Monitors", 2).replace("<h2", "<h2 id='monitors'", 1)
        + (f"<div class='card note'>{html.escape(note)}</div>" if note else "")
        + (
            f"<div class='card note'>{icon('pause')}This copy of the scanner is "
            f"held at {MODE_NAMES[cap]} by its setup, so neither monitor goes past "
            f"{MODE_NAMES[cap]} here, whatever you pick.</div>"
            if (cap := forced_mode()) is not None
            else ""
        )
        + f"<div class='grid'>{cards}</div><p class='muted'>{SELLING_NOTE}</p>"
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
        elif name in TOGGLES:
            await option_set(name, 1 if value == "1" else 0)
        elif name in LIMITS:
            low, high = LIMITS[name]
            try:
                amount = float(value)
            except ValueError:
                amount = None
            if amount is None or amount < low or (high is not None and amount > high):
                raise web.HTTPFound(f"{home}settings?bad={name}#{name}")
            kept = await option_set(name, amount)
            if name.endswith("_interval"):
                jobs.apply_interval(name, float(kept))
        else:
            raise web.HTTPBadRequest(text="That isn't a setting.")
        raise web.HTTPFound(f"{home}settings?saved={name}#{name}")

    saved = request.query.get("saved", "")
    bad = request.query.get("bad", "")
    note = ""
    if saved in LABELS:
        note = f"{LABELS[saved][0]} saved."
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
        if name in TOGGLES:
            on = bool(int(OPTIONS.get(name, 0)))
            return (
                f"<div class='row' id='{name}'><span class='grow'>{label}</span>"
                f"<span class='muted'>{'On' if on else 'Off'}</span>"
                + form(
                    request,
                    "settings",
                    f"<input type='hidden' name='name' value='{name}'>"
                    f"<input type='hidden' name='value' value='{0 if on else 1}'>",
                    "Turn Off" if on else "Turn On",
                ).replace(
                    "<button type='submit'>",
                    f"<button type='submit' class='small{' ghost' if on else ''}'>",
                )
                + "</div>"
            )
        low, high = LIMITS[name]
        allowed = (
            f"{number(low)} to {number(high)}"
            if high is not None
            else f"{number(low)}+"
        )
        return (
            f"<div class='row' id='{name}'><span class='grow'>{label}"
            f"<span class='sub'>{allowed}{unit if unit in ('', '%') else f' {unit}'}</span></span>"
            + form(
                request,
                "settings",
                f"<input type='hidden' name='name' value='{name}'>"
                f"<input name='value' inputmode='decimal' aria-label='{label}' "
                f"value='{number(OPTIONS.get(name, 0))}'>",
                "Save",
            )
            .replace("<form ", "<form class='actions' ", 1)
            .replace("<button type='submit'>", "<button type='submit' class='small'>")
            + "</div>"
        )

    body = heading("settings", "Settings") + (
        f"<div class='card note'>{html.escape(note)}</div>" if note else ""
    )
    for group, (title, names) in GROUPS.items():
        body += (
            heading(GROUP_ICONS[group], title, 2)
            + "<div class='card'>"
            + "".join(map(row, names))
            + "</div>"
        )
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


async def buy(request: web.Request) -> web.Response:
    """Buy one token now, after its usual checks, or show what the checks say."""
    row_id = int(request.match_info["id"])
    token = await tokens_get_by_id(row_id, "tokens")
    if token is None or token.get("source") == "v4":
        raise web.HTTPNotFound()
    preview = request.match_info["how"] == "preview"
    text = await audit_pair(token, preview=preview, force_buy=not preview)
    if not preview:
        return result(
            request, "Buy", str(text or ""), f"tokens/{row_id}", "Back to Token"
        )
    symbol = token.get("symbol") or "?"
    return respond(
        request,
        "Preview Buy",
        heading("cart", f"Preview Buy: ${symbol}")
        + f"<div class='card'>{message(str(text or ''))}</div><div class='actions'>"
        + ask_button(
            request,
            f"tokens/{row_id}/buy",
            "Buy",
            f"Buy ${symbol}?",
            "Buy",
            f"It spends {OPTIONS['buy_amount_eth']:g} ETH from your wallet now.",
            small=False,
        )
        + f"<a class='button quiet' href='{request.app[HOME]}tokens/{row_id}'>"
        "Back to Token</a></div>",
    )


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
    stamp = datetime.now().strftime("%Y-%m-%d")
    return web.Response(
        body=buf.getvalue().encode("utf-8-sig"),
        content_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={name}_{stamp}.csv"},
    )
