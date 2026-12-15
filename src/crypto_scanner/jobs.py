"""Running the monitors and watchers on timers, and sending their alerts."""

import asyncio
import inspect
import math
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import sentry_sdk

from . import push
from .db.alerts import alert_add
from .db.options import option_set
from .db.tokens import clear_archive, db_total_mb
from .health import scanner_health
from .helpers import plain
from .settings import (
    MODE_LIVE,
    MODE_OFF,
    MODE_WATCH,
    MONITORS,
    OPTIONS,
    SETTINGS,
    current_mode,
)
from .trading.monitors import run_pairs_monitor, run_sell_monitor
from .trading.trending import run_trending_monitor
from .trading.watchers import watch_new_pairs, watch_pair_metadata

DEFAULT_INTERVAL_MINUTES = 60
LIVE_FIRST_RUN_SECONDS = 60
REMIND_AFTER = timedelta(hours=12)
REPORTED: dict[str, dict[str, Any]] = {}
TASKS: dict[str, asyncio.Task] = {}
NEXT_RUN: dict[str, datetime] = {}


async def send_alert(text: str, links: list[tuple[str, str]] | None = None) -> None:
    """Keep an alert for the website's Alerts page, and pass it as plain text
    to the host's notify if it gave one, or else push it to the owner's devices. text is the scanner's message format:
    *bold* titles and tree lines, shown as headings and lists on the website."""
    try:
        await alert_add(text, links)
    except Exception as e:
        sentry_sdk.capture_exception(e)
    if SETTINGS.notify is not None:
        try:
            sent = SETTINGS.notify(plain(text))
            if inspect.isawaitable(sent):
                await sent
        except Exception as e:
            sentry_sdk.capture_exception(e)
    else:
        await push.send(plain(text))


def _branches(lines: list[str]) -> str:
    return "\n".join(
        f" {'└' if i == len(lines) - 1 else '├'} {line}" for i, line in enumerate(lines)
    )


def _charts(result: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        (f"{symbol} Chart", f"https://dexscreener.com/base/{pair}")
        for symbol, pair in result.get("charts", [])
    ]


async def _send_buys(name: str) -> None:
    if name == "New Token Monitor":
        result = await run_pairs_monitor()
        if isinstance(result, str):
            return
        source = "🆕 New"
    else:
        result = await run_trending_monitor()
        source = "📈 Trending"

    result = result or {}
    buys, failed = result.get("buys", []), result.get("failed", [])
    watched = (
        result.get("watched", []) if int(OPTIONS.get("watch_alerts_enabled", 0)) else []
    )
    if not int(OPTIONS.get("buy_alerts_enabled", 1)):
        buys = []
        result["charts"] = []
    if not (buys or failed or watched):
        return

    text = "\n\n".join(
        f"{title}\n{_branches(lines)}"
        for title, lines in (
            (f"🛒 *{source}: Bought*", buys),
            (f"👀 *{source}: Would Buy* (watch only)", watched),
            (f"⚠️ *{source}: Buy Failed*", failed),
        )
        if lines
    )
    if result.get("positions") and buys:
        held, max_positions = result["positions"]
        text += f"\n\n💼 Positions: {held}/{max_positions}"
    await send_alert(text, _charts(result))


async def _send_sells(name: str) -> None:
    result = await run_sell_monitor() or {}
    sells = (
        result.get("sells", []) if int(OPTIONS.get("profit_alerts_enabled", 1)) else []
    )
    losses = (
        result.get("losses", []) if int(OPTIONS.get("loss_alerts_enabled", 1)) else []
    )
    paper = (
        result.get("paper", []) if int(OPTIONS.get("watch_alerts_enabled", 0)) else []
    )
    if not (sells or losses or paper):
        return

    text = "\n\n".join(
        f"{title}\n{_branches(lines)}"
        for title, lines in (
            ("💰 *Sold*", sells),
            ("🚨 *Lost*", losses),
            ("👀 *Would Have Sold* (watch only)", paper),
        )
        if lines
    )
    if result.get("positions") and (sells or losses):
        held, max_positions = result["positions"]
        text += f"\n\n💼 Positions: {held}/{max_positions}"
    await send_alert(text, _charts(result))


async def _send_health(name: str) -> None:
    cleaned = []
    try:
        before = await db_total_mb()
        limit = float(OPTIONS.get("db_cleanup_mb") or 0)
        if limit and before >= limit:
            removed = await clear_archive()
            after = await db_total_mb()
            cleaned.append(
                f"🧹 *Database Auto-cleaned* — {before:.2f} → {after:.2f} MB, "
                f"{removed} rejected tokens and old trades removed "
                f"(limit {limit:g} MB)"
            )
    except Exception as e:
        sentry_sdk.capture_exception(e)

    report = await scanner_health()

    events = list(cleaned)
    if report["low_eth"]:
        for monitor in MONITORS:
            if current_mode(monitor) != MODE_LIVE:
                continue
            try:
                await option_set(f"{monitor}_mode", MODE_WATCH)
            except Exception as e:
                sentry_sdk.capture_exception(e)
                OPTIONS[f"{monitor}_mode"] = MODE_WATCH
        apply_modes()
        events.append("👀 *Switched to Watch* — insufficient ETH balance")

    now = datetime.now(timezone.utc)
    current = {alert.split(":")[0]: alert for alert in report["alerts"]}
    new = [alert for key, alert in current.items() if key not in REPORTED]
    fixed = [
        (key, now - REPORTED.pop(key)["since"])
        for key in list(REPORTED)
        if key not in current
    ]
    reminders = []
    for key, alert in current.items():
        seen = REPORTED.setdefault(key, {"since": now, "reminded": False})
        if not seen["reminded"] and now - seen["since"] >= REMIND_AFTER:
            seen["reminded"] = True
            reminders.append(alert)

    sections = []
    if events or new:
        sections.append(
            "🚨 *Scanner Health Alert*\n\n"
            + "\n".join(f"• {alert}" for alert in events + new)
        )
    if reminders:
        sections.append(
            "⏰ *Still a Problem* (over 12 hours)\n\n"
            + "\n".join(f"• {alert}" for alert in reminders)
        )
    if fixed:
        sections.append(
            "✅ *Scanner Health Recovered*\n\n"
            + "\n".join(
                f"• {key} is fine again, after "
                f"{int(gone.total_seconds() // 3600)}h "
                f"{int(gone.total_seconds() % 3600 // 60)}m"
                for key, gone in fixed
            )
        )

    if sections:
        await send_alert(
            "\n\n".join(sections),
            [("Open Database Dashboard", SETTINGS.db_dashboard_url)]
            if report.get("db_problem") and SETTINGS.db_dashboard_url
            else None,
        )


JOBS: dict[str, dict[str, Any]] = {
    "New Tokens Watcher": {
        "kind": "loop",
        "callback": watch_new_pairs,
        "monitor": "new",
    },
    "Token Details Watcher": {
        "kind": "loop",
        "callback": watch_pair_metadata,
        "monitor": "new",
    },
    "New Token Monitor": {
        "kind": "repeating",
        "callback": _send_buys,
        "monitor": "new",
        "interval": "new_monitor_interval",
        "first": 240,
    },
    "Sell Monitor": {
        "kind": "repeating",
        "callback": _send_sells,
        "interval": "sell_monitor_interval",
        "first": 360,
    },
    "Trending Token Monitor": {
        "kind": "repeating",
        "callback": _send_buys,
        "monitor": "trending",
        "interval": "trending_monitor_interval",
        "first": 480,
    },
    "Scanner Health": {
        "kind": "repeating",
        "callback": _send_health,
        "interval": "health_check_interval",
        "first": 600,
    },
}


def _wanted(name: str) -> bool:
    cfg = JOBS[name]
    return any(
        current_mode(m) != MODE_OFF
        for m in ((cfg["monitor"],) if cfg.get("monitor") else MONITORS)
    )


def apply_modes() -> None:
    """Start or stop each job to match the monitors' modes."""
    for name in JOBS:
        if _wanted(name) != (name in TASKS):
            _set_job(name, enabled=_wanted(name), first=LIVE_FIRST_RUN_SECONDS)


def apply_interval(interval_setting: str, minutes: float) -> tuple[str, bool] | None:
    """Restart the job that uses this interval setting. Returns its name and
    whether it's running."""
    for name, cfg in JOBS.items():
        if cfg.get("interval") == interval_setting:
            return name, _set_job(name, minutes=minutes, first=LIVE_FIRST_RUN_SECONDS)
    return None


def start_jobs() -> None:
    for name in JOBS:
        _set_job(name)


async def stop_jobs() -> None:
    tasks = list(TASKS.values())
    TASKS.clear()
    NEXT_RUN.clear()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def job_status(job_name: str) -> tuple[str, str]:
    """When the job runs next, as ("14:05", "3m"), or why it doesn't, as
    ("Off", "")."""
    next_run = NEXT_RUN.get(job_name)
    if job_name not in TASKS or next_run is None:
        monitor = JOBS.get(job_name, {}).get("monitor")
        if monitor and current_mode(monitor) == MODE_OFF:
            return "Off", ""
        if JOBS.get(job_name, {}).get("kind") == "loop" and job_name in TASKS:
            return "Running", ""
        return "Not Scheduled", ""

    tz = ZoneInfo(SETTINGS.timezone)
    when = next_run.astimezone(tz)
    seconds = (when - datetime.now(tz)).total_seconds()
    if seconds < 0:
        return when.strftime("%H:%M"), "soon"
    hours, minutes = divmod(math.ceil(seconds / 60), 60)
    return when.strftime("%H:%M"), f"{hours}h {minutes}m" if hours else f"{minutes}m"


def _set_job(
    name: str,
    enabled: bool | None = None,
    minutes: float | None = None,
    first: float | None = None,
) -> bool:
    cfg = JOBS[name]
    old = TASKS.pop(name, None)
    NEXT_RUN.pop(name, None)
    if old is not None:
        old.cancel()

    if enabled is None:
        enabled = _wanted(name)
    if not enabled:
        return False

    if cfg["kind"] == "loop":
        callback = cfg["callback"]

        async def keep_running() -> None:
            while True:
                try:
                    await callback()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"❌ Task Crashed: {name} - Error: {e} — restarting in 30s")
                    sentry_sdk.capture_exception(e)
                    await asyncio.sleep(30)
                else:
                    await asyncio.sleep(1)

        TASKS[name] = asyncio.create_task(keep_running(), name=name)
        return True

    if minutes is None:
        minutes = float(OPTIONS.get(cfg["interval"]) or DEFAULT_INTERVAL_MINUTES)
    if minutes <= 0:
        return False

    async def repeat(delay: float) -> None:
        while True:
            await asyncio.sleep(delay)
            delay = minutes * 60
            NEXT_RUN[name] = datetime.now(timezone.utc) + timedelta(seconds=delay)
            try:
                await cfg["callback"](name)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                sentry_sdk.capture_exception(e)

    delay = cfg["first"] if first is None else first
    NEXT_RUN[name] = datetime.now(timezone.utc) + timedelta(seconds=delay)
    TASKS[name] = asyncio.create_task(repeat(delay), name=name)
    return True
