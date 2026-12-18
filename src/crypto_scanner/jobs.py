"""Running the Trending Token Monitor, the sell monitor and the health check on
timers, and sending their alerts."""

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
from .db.tokens import clear_archive, clear_older_than, db_total_mb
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
from .trading.monitors import run_sell_monitor
from .trading.trending import run_trending_monitor

DEFAULT_INTERVAL_MINUTES = 60
LIVE_FIRST_RUN_SECONDS = 60
REMIND_AFTER = timedelta(hours=12)
REPORTED: dict[str, dict[str, Any]] = {}
LAST_HEALTH: dict[str, Any] = {}
TASKS: dict[str, asyncio.Task] = {}
NEXT_RUN: dict[str, datetime] = {}


async def send_alert(text: str, links: list[tuple[str, str]] | None = None) -> None:
    """Keep an alert for Recent Alerts on the Health page, and pass it as plain text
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


async def _send_buys(name: str) -> None:
    """Run the Trending Token Monitor. Buys and picks show on Positions; only a
    failed buy is an alert."""
    failed = ((await run_trending_monitor()) or {}).get("failed", [])
    if failed:
        await send_alert(f"⚠️ *Buy Failed* ({name})\n{_branches(failed)}")


async def _send_sells(name: str) -> None:
    """Run the sell monitor. Sells show on Positions, and aren't alerts."""
    await run_sell_monitor()


async def _send_health(name: str) -> None:
    """Remove history older than keep_days, clean the database when it's near
    its limit, then alert on health problems: when they start, after 12 hours,
    and when they're fixed."""
    try:
        keep = int(OPTIONS.get("keep_days") or 0)
        if keep:
            await clear_older_than(keep)
        limit = float(OPTIONS.get("db_cleanup_mb") or 0)
        if limit and await db_total_mb() >= limit:
            await clear_archive()
    except Exception as e:
        sentry_sdk.capture_exception(e)

    report = await scanner_health()
    LAST_HEALTH.update(report=report, at=datetime.now(timezone.utc))

    events = []
    if report["low_eth"]:
        switched = [m for m in MONITORS if current_mode(m) == MODE_LIVE]
        for monitor in switched:
            try:
                await option_set(f"{monitor}_mode", MODE_WATCH)
            except Exception as e:
                sentry_sdk.capture_exception(e)
                OPTIONS[f"{monitor}_mode"] = MODE_WATCH
        apply_modes()
        if switched:
            events.append(
                "👀 *Switched to Watch*: the wallet is below the minimum balance, "
                "so nothing more is bought"
            )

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
            "⚠️ *Health Problem*\n\n" + "\n".join(f"• {alert}" for alert in events + new)
        )
    if reminders:
        sections.append(
            "⏰ *Still a Problem* (over 12 hours)\n\n"
            + "\n".join(f"• {alert}" for alert in reminders)
        )
    if fixed:
        sections.append(
            "✅ *Health Fixed*\n\n"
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
    "Trending Token Monitor": {
        "callback": _send_buys,
        "monitor": MONITORS,
        "interval": "trending_monitor_interval",
        "first": 240,
    },
    "Sell Monitor": {
        "callback": _send_sells,
        "monitor": MONITORS,
        "interval": "sell_monitor_interval",
        "first": 360,
    },
    "Scanner Health": {
        "callback": _send_health,
        "monitor": MONITORS,
        "interval": "health_check_interval",
        "first": 600,
    },
}


def _wanted(name: str) -> bool:
    """A job runs while any of its monitors is on."""
    return any(current_mode(m) != MODE_OFF for m in JOBS[name]["monitor"])


def apply_modes() -> None:
    """Start or stop each job to match the monitors' modes."""
    for name in JOBS:
        if _wanted(name) != (name in TASKS):
            _set_job(name, enabled=_wanted(name), first=LIVE_FIRST_RUN_SECONDS)


def apply_interval(interval_setting: str, minutes: float) -> tuple[str, bool] | None:
    """Restart every job that uses this interval setting. Returns the first
    one's name and whether it's running."""
    restarted = [
        (name, _set_job(name, minutes=minutes, first=LIVE_FIRST_RUN_SECONDS))
        for name, cfg in JOBS.items()
        if cfg.get("interval") == interval_setting
    ]
    return restarted[0] if restarted else None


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
        watched = JOBS.get(job_name, {}).get("monitor", ())
        if watched and all(current_mode(m) == MODE_OFF for m in watched):
            return "Off", ""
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
