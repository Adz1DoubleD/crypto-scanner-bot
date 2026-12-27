"""The scanner's health check: RPCs, wallet, database and monitors."""

import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import sentry_sdk

from .db.core import db_session
from .db.tokens import db_total_mb, tokens_get_by_status
from .networks import NETWORKS
from .settings import (
    MODE_LIVE,
    MODE_NAMES,
    MODE_OFF,
    OPTIONS,
    SETTINGS,
    current_mode,
    forced_mode,
)
from .trading.token_monitor import MONITOR_RUN
from .w3 import RPC_ERRORS, get_w3_service
from .w3.tools import fetch_network_bal

STARTED_AT = datetime.now(timezone.utc)


async def scanner_health() -> dict:
    """Check the RPCs, wallet, database and monitors, without changing anything.

    Returns "text" for a Health screen, "alerts" (empty when all is well),
    "low_eth", "eth", "db_problem" and "open_positions".
    """
    trading_on = current_mode() == MODE_LIVE
    alerts = []

    try:
        following = [
            p
            for p in await tokens_get_by_status(status=None, table="positions") or []
            if p.get("status") in ("monitoring", "paper")
        ]
    except Exception as e:
        sentry_sdk.capture_exception(e)
        following = []
    open_positions = sum(p["status"] == "monitoring" for p in following)
    watch_open = len(following) - open_positions
    alerts += [
        f"⚠️ *Not Followed*: ${p.get('symbol') or '?'} has no entry price, so its "
        "stop-loss and take-profit don't run. Sell or remove it."
        for p in following
        if not float(p.get("entry_price_eth") or 0)
    ]

    db_problem = True
    try:
        mb = await db_total_mb()
        async with db_session() as cur:
            await cur.execute("SHOW GRANTS FOR CURRENT_USER()")
            grants = " ".join(str(r) for r in await cur.fetchall())
        limit = float(OPTIONS.get("db_cleanup_mb") or 0)
        if "INSERT" not in grants and "ALL PRIVILEGES" not in grants:
            db_line = f"🔴 Read-only ({mb:.2f} MB)"
            alerts.append("🗄️ *Database*: read-only, nothing can be saved")
        elif limit and mb >= limit:
            db_line = f"🟡 {mb:.2f} MB"
            alerts.append(
                f"🗄️ *Database*: `{mb:.2f} MB`, still over the {limit:g} MB clean-up level"
            )
        else:
            db_line = f"🟢 {mb:.2f} MB"
            db_problem = False
    except Exception as e:
        sentry_sdk.capture_exception(e)
        db_line = "🔴 Offline"
        alerts.append("🔥 *Database*: connection failed")

    networks = sorted(NETWORKS.items())
    rpc_checks = await asyncio.gather(
        *(get_w3_service(conf) for _, conf in networks), return_exceptions=True
    )
    rpc_lines = []
    for (name, _), result in zip(networks, rpc_checks, strict=True):
        if isinstance(result, BaseException):
            sentry_sdk.capture_exception(result)
            rpc_lines.append(f"{name}: 🔴 Check failed")
            alerts.append(f"🔥 *{name} RPC*: check failed")
            continue
        lines, down = result
        up, total = len(lines) - len(down), len(lines)
        if not down:
            rpc_lines.append(f"{name}: 🟢 {up}/{total} up")
        elif len(down) == total:
            rpc_lines.append(f"{name}: 🔴 all down")
            alerts.append(f"🔥 *{name} RPC*: all {total} nodes down")
        else:
            names = ", ".join(d.replace("❌ ", "") for d in down)
            rpc_lines.append(f"{name}: 🟡 {up}/{total} up ({names})")

    total_eth = 0.0
    failed = []
    balances = await asyncio.gather(
        *(
            fetch_network_bal(name, conf, SETTINGS.wallet_address)
            for name, conf in NETWORKS.items()
        ),
        return_exceptions=True,
    )
    for name, res in zip(NETWORKS, balances, strict=True):
        if isinstance(res, BaseException) and not isinstance(res, RPC_ERRORS):
            sentry_sdk.capture_exception(res)
        eth = None if isinstance(res, BaseException) else res[1]
        if eth is None:
            failed.append(name)
        else:
            total_eth += eth

    minimum = float(OPTIONS.get("min_eth_balance") or 0)
    eth_low = not failed and total_eth < minimum
    if trading_on and eth_low:
        alerts.append(
            f"⚠️ *Low ETH Balance*: `{total_eth:.4f} ETH`, "
            f"below the {minimum:g} ETH minimum"
        )
    elif trading_on and failed and total_eth < minimum:
        alerts.append(
            f"⚠️ *ETH Balance Unknown*: couldn't read {', '.join(failed)}, "
            f"the rest add up to `{total_eth:.4f} ETH` "
            f"(minimum {minimum:g})"
        )

    if current_mode() != MODE_OFF:
        every = timedelta(minutes=float(OPTIONS.get("token_monitor_interval") or 60))
        if MONITOR_RUN.get("error"):
            alerts.append(
                f"📈 *Token Monitor*: pool list failed ({MONITOR_RUN['error']})"
            )
        elif MONITOR_RUN and not MONITOR_RUN.get("fetched"):
            alerts.append("📈 *Token Monitor*: the pool list came back empty")
        elif (
            datetime.now(timezone.utc) - MONITOR_RUN.get("at", STARTED_AT) >= 2 * every
        ):
            last = MONITOR_RUN.get("at")
            alerts.append(
                "📈 *Token Monitor*: hasn't run "
                + (
                    f"since {last.astimezone(ZoneInfo(SETTINGS.timezone)):%H:%M}"
                    if last
                    else "since start-up"
                )
                + f", due every {every.total_seconds() / 60:g} min"
            )

    forced = forced_mode()
    monitors = (
        [
            f"📈 Token Monitor: {MODE_NAMES[current_mode()]}"
            + (
                f" · last run {MONITOR_RUN['at'].astimezone(ZoneInfo(SETTINGS.timezone)):%H:%M}, "
                f"{MONITOR_RUN['fetched']} pools"
                if MONITOR_RUN
                else ""
            ),
        ]
        + (
            [f"Capped at {MODE_NAMES[forced]} for this run"]
            if forced is not None
            else []
        )
        + [
            f"Open positions: {open_positions}"
            + (f" · Watch picks open: {watch_open}" if watch_open else ""),
        ]
    )
    wallet = [
        f"ETH: {total_eth:.4f}"
        if not failed
        else f"ETH: check failed for {', '.join(failed)}"
    ]
    sections = (
        ("🌐 *Web3*", rpc_lines),
        ("💰 *Wallet*", wallet),
        ("🗄️ *Database*", [db_line]),
        ("🛰️ *Monitor*", monitors),
    )
    text = "\n\n".join(
        title
        + "\n"
        + "\n".join(
            f" {'└' if i == len(lines) - 1 else '├'} {line}"
            for i, line in enumerate(lines)
        )
        for title, lines in sections
    )
    return {
        "text": text,
        "alerts": alerts,
        "low_eth": eth_low and trading_on,
        "open_positions": open_positions,
        "eth": None if failed else total_eth,
        "db_problem": db_problem,
    }
