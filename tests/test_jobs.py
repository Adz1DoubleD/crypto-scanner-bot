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
async def test_buy_alert_lists_buys_watched_and_failures(monkeypatch, alerts):
    OPTIONS["watch_alerts_enabled"] = 1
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

    text, links = last(alerts)
    assert text == (
        "🛒 *🆕 New: Bought*\n └ $AAA · 2.00 ETH liquidity\n\n"
        "👀 *🆕 New: Would Buy* (watch only)\n └ $BBB · 3.00 ETH liquidity\n\n"
        "⚠️ *🆕 New: Buy Failed*\n └ ❌ CCC — reverted\n\n"
        "💼 Positions: 2/3"
    )
    assert links == [("AAA Chart", "https://dexscreener.com/base/0xpair")]


@pytest.mark.asyncio
async def test_a_host_gets_each_alert_too(monkeypatch, alerts):
    told = []
    monkeypatch.setattr(SETTINGS, "notify", AsyncMock(side_effect=told.append))
    monkeypatch.setattr(
        jobs, "run_sell_monitor", AsyncMock(return_value={"sells": ["$A · +60%"]})
    )

    await jobs._send_sells("Sell Monitor")

    assert told == ["Sold\n- $A · +60%"]
    assert last(alerts)[0] == "💰 *Sold*\n └ $A · +60%"


@pytest.mark.asyncio
async def test_a_failing_host_notify_still_keeps_the_alert(monkeypatch, alerts):
    reported = []
    monkeypatch.setattr(jobs.sentry_sdk, "capture_exception", reported.append)
    monkeypatch.setattr(SETTINGS, "notify", lambda text: 1 / 0)

    await jobs.send_alert("🚨 *Lost*")

    assert last(alerts) == ("🚨 *Lost*", None)
    assert isinstance(reported[0], ZeroDivisionError)


@pytest.mark.asyncio
async def test_watch_only_alerts_have_no_positions_line(monkeypatch, alerts):
    OPTIONS["watch_alerts_enabled"] = 1
    monkeypatch.setattr(
        jobs,
        "run_trending_monitor",
        AsyncMock(return_value={"watched": ["$BBB"], "positions": (0, 3)}),
    )

    await jobs._send_buys("Trending Token Monitor")

    text = last(alerts)[0]
    assert text.startswith("👀 *📈 Trending: Would Buy*")
    assert "Positions" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "result,alerts_on",
    [("📭 No new tokens ready to audit", 1), ({}, 1), ({"buys": ["$A"]}, 0)],
    ids=["nothing-to-audit", "empty", "alerts-off"],
)
async def test_quiet_runs_send_nothing(monkeypatch, alerts, result, alerts_on):
    OPTIONS["buy_alerts_enabled"] = alerts_on
    monkeypatch.setattr(jobs, "run_pairs_monitor", AsyncMock(return_value=result))

    await jobs._send_buys("New Token Monitor")

    alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_sell_alert(monkeypatch, alerts):
    monkeypatch.setattr(
        jobs,
        "run_sell_monitor",
        AsyncMock(
            return_value={
                "sells": ["$A · take-profit · +60.00%"],
                "losses": ["$B · stop-loss · -21.00%"],
                "charts": [],
                "positions": (1, 3),
            }
        ),
    )

    await jobs._send_sells("Sell Monitor")

    assert last(alerts)[0] == (
        "💰 *Sold*\n └ $A · take-profit · +60.00%\n\n"
        "🚨 *Lost*\n └ $B · stop-loss · -21.00%"
        "\n\n💼 Positions: 1/3"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profit,loss,expected",
    [
        (0, 1, "🚨 *Lost*\n └ $B · rug · -40.00%"),
        (1, 0, "💰 *Sold*\n └ $A · sold half · +31.00%"),
        (0, 0, None),
    ],
)
async def test_profit_and_loss_alerts_switch_off_separately(
    monkeypatch, alerts, profit, loss, expected
):
    OPTIONS.update(profit_alerts_enabled=profit, loss_alerts_enabled=loss)
    monkeypatch.setattr(
        jobs,
        "run_sell_monitor",
        AsyncMock(
            return_value={
                "sells": ["$A · sold half · +31.00%"],
                "losses": ["$B · rug · -40.00%"],
                "charts": [],
            }
        ),
    )

    await jobs._send_sells("Sell Monitor")

    if expected is None:
        alerts.assert_not_awaited()
    else:
        assert last(alerts)[0] == expected


@pytest.mark.asyncio
async def test_with_buy_alerts_off_would_buys_and_failures_still_arrive(
    monkeypatch, alerts
):
    OPTIONS.update(buy_alerts_enabled=0, watch_alerts_enabled=1)
    monkeypatch.setattr(
        jobs,
        "run_pairs_monitor",
        AsyncMock(
            return_value={
                "buys": ["$AAA"],
                "watched": ["$BBB"],
                "failed": ["❌ CCC — reverted"],
                "charts": [("AAA", "0xpair")],
                "positions": (2, 3),
            }
        ),
    )

    await jobs._send_buys("New Token Monitor")

    assert last(alerts) == (
        "👀 *🆕 New: Would Buy* (watch only)\n └ $BBB\n\n"
        "⚠️ *🆕 New: Buy Failed*\n └ ❌ CCC — reverted",
        [],
    )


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
    [([4.5, 1.2], True), ([3.9], False)],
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
    assert (
        alerts.await_args is not None
        and "🧹 *Database Auto-cleaned* — 4.50 → 1.20 MB, 861 rejected tokens and old "
        "trades removed (limit 4 MB)"
        in last(alerts)[0]
    ) is cleaned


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
    OPTIONS.update(new_mode=0, trending_mode=1, trending_monitor_interval=30)

    jobs.start_jobs()

    assert sorted(jobs.TASKS) == [
        "Scanner Health",
        "Sell Monitor",
        "Trending Token Monitor",
    ]
    assert jobs.job_status("Trending Token Monitor")[1] == "0h 8m"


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
    assert jobs.job_status("New Token Monitor")[1] == "0h 1m"


async def asyncio_tick():
    import asyncio

    await asyncio.sleep(0)


def test_job_status_when_switched_off():
    OPTIONS["new_mode"] = 0

    assert jobs.job_status("New Token Monitor") == ("⏸️ Off", "--")
    assert jobs.job_status("Scanner Health") == ("Not Scheduled", "--")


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
    assert last(alerts)[0] == "🚨 *Scanner Health Alert*\n\n• " + rpc

    alerts.reset_mock()
    await jobs._send_health("Scanner Health")
    alerts.assert_not_awaited()

    monkeypatch.setattr(jobs, "scanner_health", health_report([]))
    await jobs._send_health("Scanner Health")
    text = last(alerts)[0]
    assert text.startswith("✅ *Scanner Health Recovered*")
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
    OPTIONS.update(new_mode=0, trending_mode=0)

    jobs.start_jobs()

    assert jobs.TASKS == {}


@pytest.mark.asyncio
async def test_changing_a_mode_only_touches_the_jobs_it_affects():
    OPTIONS.update(new_mode=0, trending_mode=1)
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
async def test_watch_results_are_sent_even_with_sell_alerts_off(monkeypatch, alerts):
    OPTIONS.update(
        profit_alerts_enabled=0, loss_alerts_enabled=0, watch_alerts_enabled=1
    )
    monkeypatch.setattr(
        jobs,
        "run_sell_monitor",
        AsyncMock(
            return_value={
                "sells": ["$A · take-profit · +60.00%"],
                "losses": [],
                "paper": ["$W · would sell half · +31.00%"],
                "charts": [],
                "positions": (0, 3),
            }
        ),
    )

    await jobs._send_sells("Sell Monitor")

    assert last(alerts)[0] == (
        "👀 *Would Have Sold* (watch only)\n └ $W · would sell half · +31.00%"
    )


@pytest.mark.asyncio
async def test_watch_alerts_are_off_unless_switched_on(monkeypatch, alerts):
    monkeypatch.setattr(
        jobs,
        "run_pairs_monitor",
        AsyncMock(return_value={"buys": ["$AAA"], "watched": ["$BBB"]}),
    )
    monkeypatch.setattr(
        jobs,
        "run_sell_monitor",
        AsyncMock(return_value={"sells": [], "losses": [], "paper": ["$W"]}),
    )

    await jobs._send_buys("New Token Monitor")
    text = last(alerts)[0]
    alerts.reset_mock()
    await jobs._send_sells("Sell Monitor")

    assert "$AAA" in text and "Would Buy" not in text
    alerts.assert_not_awaited()
