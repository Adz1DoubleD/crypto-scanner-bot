from unittest.mock import AsyncMock

import pytest

import crypto_scanner.jobs as jobs
from crypto_scanner.settings import OPTIONS, SETTINGS


@pytest.fixture(autouse=True)
def alerts(monkeypatch):
    """The alerts saved for the website, as (text, links)."""
    saved = AsyncMock()
    monkeypatch.setattr(jobs, "alert_add", saved)
    return saved


@pytest.fixture(autouse=True)
async def no_jobs_left():
    yield
    await jobs.stop_jobs()


def last(alerts):
    return alerts.await_args.args


@pytest.mark.asyncio
async def test_only_failed_buys_are_alerts(monkeypatch, alerts):
    monkeypatch.setattr(
        jobs,
        "run_pairs_monitor",
        AsyncMock(
            return_value={
                "buys": ["$AAA · 2.00 ETH liquidity"],
                "watched": ["$BBB · 3.00 ETH liquidity"],
                "failed": ["❌ CCC — reverted"],
                "charts": [("AAA", "0xpair")],
                "positions": (2, 3),
            }
        ),
    )

    await jobs._send_buys("New Token Monitor")

    assert last(alerts) == (
        "⚠️ *Buy Failed* (New Token Monitor)\n └ ❌ CCC — reverted",
        None,
    )


@pytest.mark.asyncio
async def test_a_host_gets_each_alert_too(monkeypatch, alerts):
    told = []
    monkeypatch.setattr(SETTINGS, "notify", AsyncMock(side_effect=told.append))
    monkeypatch.setattr(
        jobs, "run_trending_monitor", AsyncMock(return_value={"failed": ["❌ A — gas"]})
    )

    await jobs._send_buys("Trending Token Monitor")

    assert told == ["Buy Failed (Trending Token Monitor)\n- A — gas"]


@pytest.mark.asyncio
async def test_a_failing_host_notify_still_keeps_the_alert(monkeypatch, alerts):
    reported = []
    monkeypatch.setattr(jobs.sentry_sdk, "capture_exception", reported.append)
    monkeypatch.setattr(SETTINGS, "notify", lambda text: 1 / 0)

    await jobs.send_alert("⚠️ *Health Problem*")

    assert last(alerts) == ("⚠️ *Health Problem*", None)
    assert isinstance(reported[0], ZeroDivisionError)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result",
    [
        "📭 No new tokens ready to audit",
        {},
        {"buys": ["$A"], "watched": ["$B"], "positions": (1, 3)},
    ],
    ids=["nothing-to-audit", "empty", "buys-and-would-buys"],
)
async def test_buys_and_would_buys_send_nothing(monkeypatch, alerts, result):
    monkeypatch.setattr(jobs, "run_pairs_monitor", AsyncMock(return_value=result))

    await jobs._send_buys("New Token Monitor")

    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_sells_send_nothing(monkeypatch, alerts):
    sell = AsyncMock(
        return_value={
            "sells": ["$A · take-profit · +60.00%"],
            "losses": ["$B · stop-loss · -21.00%"],
            "paper": ["$C · +5%"],
        }
    )
    monkeypatch.setattr(jobs, "run_sell_monitor", sell)

    await jobs._send_sells("Sell Monitor")

    sell.assert_awaited_once()
    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_low_eth_switches_live_monitors_to_watch_and_alerts(monkeypatch, alerts):
    OPTIONS.update(new_mode=2, trending_mode=0)
    monkeypatch.setattr(
        jobs,
        "scanner_health",
        AsyncMock(return_value={"alerts": ["⚠️ *Low ETH Balance*"], "low_eth": True}),
    )
    saved = []

    async def option_set(name, value):
        saved.append((name, value))
        OPTIONS[name] = value

    monkeypatch.setattr(jobs, "option_set", option_set)
    jobs.start_jobs()

    await jobs._send_health("Scanner Health")

    assert saved == [("new_mode", 1)]
    assert (
        "New Token Monitor" in jobs.TASKS and "Trending Token Monitor" not in jobs.TASKS
    )
    text = last(alerts)[0]
    assert "Low ETH Balance" in text and "Switched to Watch" in text


@pytest.fixture(autouse=True)
def small_database(monkeypatch):
    monkeypatch.setattr(jobs, "db_total_mb", AsyncMock(return_value=1.0))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sizes,cleaned",
    [([4.5], True), ([3.9], False)],
    ids=["over-the-limit", "under-the-limit"],
)
async def test_the_health_job_cleans_the_database_near_its_limit(
    monkeypatch, alerts, sizes, cleaned
):
    monkeypatch.setattr(jobs, "db_total_mb", AsyncMock(side_effect=sizes))
    clear = AsyncMock(return_value=861)
    monkeypatch.setattr(jobs, "clear_archive", clear)
    monkeypatch.setattr(
        jobs, "scanner_health", AsyncMock(return_value={"alerts": [], "low_eth": False})
    )

    await jobs._send_health("Scanner Health")

    assert clear.await_count == int(cleaned)
    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_clean_goes_to_sentry_not_the_alerts(monkeypatch, alerts):
    monkeypatch.setattr(
        jobs, "db_total_mb", AsyncMock(side_effect=RuntimeError("db down"))
    )
    reported = []
    monkeypatch.setattr(jobs.sentry_sdk, "capture_exception", reported.append)
    monkeypatch.setattr(
        jobs, "scanner_health", AsyncMock(return_value={"alerts": [], "low_eth": False})
    )

    await jobs._send_health("Scanner Health")

    alerts.assert_not_awaited()
    assert str(reported[0]) == "db down"


@pytest.mark.asyncio
async def test_healthy_runs_send_nothing(monkeypatch, alerts):
    monkeypatch.setattr(
        jobs, "scanner_health", AsyncMock(return_value={"alerts": [], "low_eth": False})
    )

    await jobs._send_health("Scanner Health")

    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_start_schedules_only_what_is_switched_on():
    OPTIONS.update(new_mode=0, v4_mode=0, trending_mode=1, trending_monitor_interval=30)

    jobs.start_jobs()

    assert sorted(jobs.TASKS) == [
        "Scanner Health",
        "Sell Monitor",
        "Trending Token Monitor",
    ]
    assert jobs.job_status("Trending Token Monitor")[1] == "8m"


@pytest.mark.asyncio
async def test_changing_an_interval_reschedules_its_job():
    jobs.start_jobs()
    old = jobs.TASKS["New Token Monitor"]

    assert jobs.apply_interval("new_monitor_interval", 10) == (
        "New Token Monitor",
        True,
    )
    await asyncio_tick()
    assert old.cancelled() and jobs.TASKS["New Token Monitor"] is not old
    assert jobs.job_status("New Token Monitor")[1] == "1m"


async def asyncio_tick():
    import asyncio

    await asyncio.sleep(0)


def test_job_status_when_switched_off():
    OPTIONS["new_mode"] = 0

    assert jobs.job_status("New Token Monitor") == ("Off", "")
    assert jobs.job_status("Scanner Health") == ("Not Scheduled", "")


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [None, "https://dash.example/db"])
async def test_a_database_alert_links_to_the_dashboard_when_set(
    monkeypatch, alerts, url
):
    monkeypatch.setattr(SETTINGS, "db_dashboard_url", url)
    monkeypatch.setattr(
        jobs,
        "scanner_health",
        AsyncMock(
            return_value={
                "alerts": ["🗄️ *Database*: read-only"],
                "low_eth": False,
                "db_problem": True,
            }
        ),
    )

    await jobs._send_health("Scanner Health")

    assert last(alerts)[1] == ([("Open Database Dashboard", url)] if url else None)


def health_report(found):
    return AsyncMock(return_value={"alerts": found, "low_eth": False})


@pytest.mark.asyncio
async def test_health_alerts_once_then_says_when_it_is_fixed(monkeypatch, alerts):
    rpc = "🔥 *Base RPC*: all down"

    monkeypatch.setattr(jobs, "scanner_health", health_report([rpc]))
    await jobs._send_health("Scanner Health")
    assert last(alerts)[0] == "⚠️ *Health Problem*\n\n• " + rpc

    alerts.reset_mock()
    await jobs._send_health("Scanner Health")
    alerts.assert_not_awaited()

    monkeypatch.setattr(jobs, "scanner_health", health_report([]))
    await jobs._send_health("Scanner Health")
    text = last(alerts)[0]
    assert text.startswith("✅ *Health Fixed*")
    assert "🔥 *Base RPC* is fine again" in text


@pytest.mark.asyncio
async def test_a_long_problem_gets_one_reminder(monkeypatch, alerts):
    rpc = "🔥 *Base RPC*: all down"
    monkeypatch.setattr(jobs, "scanner_health", health_report([rpc]))
    await jobs._send_health("Scanner Health")
    jobs.REPORTED["🔥 *Base RPC*"]["since"] -= jobs.REMIND_AFTER

    await jobs._send_health("Scanner Health")
    assert last(alerts)[0].startswith("⏰ *Still a Problem*")

    alerts.reset_mock()
    await jobs._send_health("Scanner Health")
    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_both_off_schedules_nothing():
    OPTIONS.update(new_mode=0, v4_mode=0, trending_mode=0)

    jobs.start_jobs()

    assert jobs.TASKS == {}


@pytest.mark.asyncio
async def test_v4_on_its_own_runs_its_monitor_and_follows_its_picks():
    OPTIONS.update(new_mode=0, trending_mode=0, v4_mode=1)

    jobs.start_jobs()

    assert sorted(jobs.TASKS) == [
        "New Tokens Watcher",
        "Scanner Health",
        "Sell Monitor",
        "Token Details Watcher",
        "Uniswap v4 Monitor",
    ]
    assert jobs.job_status("New Token Monitor") == ("Off", "")
    assert jobs.job_status("Uniswap v4 Monitor")[1] == "5m"


@pytest.mark.asyncio
async def test_with_only_v4_on_real_positions_are_left_alone(monkeypatch):
    from crypto_scanner.trading import monitors

    OPTIONS.update(new_mode=0, trending_mode=0, v4_mode=1)
    looked = []

    async def by_status(status, table):
        looked.append(status)
        return []

    monkeypatch.setattr(monitors, "tokens_get_by_status", by_status)

    await monitors.run_sell_monitor()

    assert looked == ["paper"]


@pytest.mark.asyncio
async def test_changing_a_mode_only_touches_the_jobs_it_affects():
    OPTIONS.update(new_mode=0, v4_mode=0, trending_mode=1)
    jobs.start_jobs()
    sell, trending = jobs.TASKS["Sell Monitor"], jobs.TASKS["Trending Token Monitor"]

    OPTIONS["trending_mode"] = 2
    jobs.apply_modes()
    assert jobs.TASKS["Sell Monitor"] is sell
    assert jobs.TASKS["Trending Token Monitor"] is trending

    OPTIONS["trending_mode"] = 0
    jobs.apply_modes()
    assert jobs.TASKS == {}


@pytest.mark.asyncio
async def test_low_eth_with_nothing_on_live_switches_nothing(monkeypatch, alerts):
    OPTIONS.update(new_mode=1, trending_mode=0)
    low = "⚠️ *Low ETH Balance*: 0.001 ETH"
    monkeypatch.setattr(
        jobs,
        "scanner_health",
        AsyncMock(return_value={"alerts": [low], "low_eth": True}),
    )

    await jobs._send_health("Scanner Health")

    assert last(alerts)[0] == "⚠️ *Health Problem*\n\n• " + low
