from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

import crypto_scanner.trading.monitors as auto
from conftest import freeze_datetime, utc
from crypto_scanner.trading import token_monitor


@pytest.fixture
def strat(monkeypatch):
    conf = {"chain_id": 8453}
    settings = {
        "min_liq_usd": 250_000,
        "min_momentum_h1": 3.0,
        "max_positions": 5,
        "buy_amount_eth": 0.0001,
        "trading_enabled": 1,
    }
    monkeypatch.setattr(token_monitor, "OPTIONS", settings)
    monkeypatch.setattr(token_monitor, "NETWORKS", {"Base": conf})

    gp = {"sell_tax": 0.0}
    m = SimpleNamespace(
        conf=conf,
        settings=settings,
        gp=gp,
        held=AsyncMock(return_value=[]),
        candidates=AsyncMock(return_value=([], None)),
        audit=AsyncMock(return_value=("clear", True, gp)),
        honeypot=AsyncMock(return_value=True),
        simulate=AsyncMock(return_value=True),
        buy=AsyncMock(return_value=("0xbuytx", None)),
        metrics=AsyncMock(
            return_value={"price_eth": 1.0, "liq_eth": 1000.0, "success": True}
        ),
        position_add=AsyncMock(),
        strat_add=AsyncMock(),
        capture=MagicMock(),
    )
    monkeypatch.setattr(token_monitor, "tokens_get_by_status", m.held)
    monkeypatch.setattr(token_monitor, "fetch_candidates", m.candidates)
    monkeypatch.setattr(token_monitor, "get_security_audit", m.audit)
    monkeypatch.setattr(token_monitor, "check_honeypot", m.honeypot)
    monkeypatch.setattr(token_monitor, "simulate_sell", m.simulate)
    monkeypatch.setattr(token_monitor, "execute_buy", m.buy)
    monkeypatch.setattr(token_monitor, "get_token_metrics", m.metrics)
    monkeypatch.setattr(
        token_monitor, "fetch_eth_usd_price", AsyncMock(return_value=3000.0)
    )
    monkeypatch.setattr(
        token_monitor, "trade_result", AsyncMock(return_value={"eth_spent": 0.0001})
    )
    monkeypatch.setattr(token_monitor, "tokens_position_add", m.position_add)
    monkeypatch.setattr(token_monitor, "tokens_checked_add", m.strat_add)
    monkeypatch.setattr(
        token_monitor, "sentry_sdk", SimpleNamespace(capture_exception=m.capture)
    )
    return m


def cand(symbol, liq=500_000, h1=10.0, created_at="2024-01-01T00:00:00Z", fdv=0.0):
    return {
        "symbol": symbol,
        "token_addr": f"0x{symbol.lower()}",
        "pair_addr": f"0xpair-{symbol.lower()}",
        "liq_usd": liq,
        "fdv_usd": fdv,
        "change_h1": h1,
        "created_at": created_at,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "max_fdv,bought",
    [(25_000_000, ["0xsmall", "0xunknown"]), (0, ["0xbig", "0xsmall", "0xunknown"])],
    ids=["skips-big-tokens", "cap-off"],
)
async def test_strategy_skips_tokens_worth_more_than_the_max_fdv(
    strat, max_fdv, bought
):
    strat.settings["max_fdv_usd"] = max_fdv
    strat.candidates.return_value = (
        [
            cand("BIG", fdv=2_000_000_000, h1=12.0),
            cand("SMALL", fdv=25_000_000, h1=11.0),
            cand("UNKNOWN", h1=10.0),
        ],
        None,
    )

    await token_monitor.run_token_monitor()

    assert [c.args[1] for c in strat.buy.await_args_list] == bought


@pytest.mark.asyncio
async def test_a_run_without_the_eth_price_checks_and_rejects_nothing(
    strat, monkeypatch
):
    monkeypatch.setattr(
        token_monitor, "fetch_eth_usd_price", AsyncMock(return_value=0.0)
    )
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "Couldn't read the ETH price" in summary
    strat.strat_add.assert_not_awaited()
    strat.buy.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "slip,bought", [({"router": "0xr"}, True), (None, False)], ids=["known", "unknown"]
)
async def test_slipstream_pools_are_only_bought_from_known_factories(
    strat, monkeypatch, slip, bought
):
    monkeypatch.setattr(token_monitor, "open_w3", AsyncMock())
    monkeypatch.setattr(
        token_monitor, "pool_kind", AsyncMock(return_value=(None, None, slip))
    )
    strat.candidates.return_value = (
        [{**cand("A"), "dex": "aerodrome-slipstream"}],
        None,
    )

    summary = (await token_monitor.run_token_monitor())["text"]

    assert strat.buy.await_count == int(bought)
    if not bought:
        strat.strat_add.assert_awaited_once_with(
            "0xa", "0xpair-a", "A", "metrics-rejected"
        )
        assert "Slipstream version not supported" in summary


@pytest.mark.asyncio
async def test_strategy_filters_by_liquidity_and_momentum(strat):
    strat.candidates.return_value = (
        [
            cand("LOW", liq=249_999),
            cand("FLAT", h1=2.9),
            cand("EDGE", liq=250_000, h1=3.0),
        ],
        None,
    )

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "Fetched: `3` pools" in summary
    assert "Found: `1`" in summary
    strat.buy.assert_awaited_once_with(
        strat.conf, "0xedge", 0.0001, "0xpair-edge", buy_tax=None
    )


@pytest.mark.asyncio
async def test_strategy_uses_configured_thresholds_and_buy_amount(strat):
    strat.settings.update(
        min_liq_usd=1_000_000,
        min_momentum_h1=20.0,
        buy_amount_eth=0.5,
    )
    strat.candidates.return_value = (
        [cand("A", liq=999_999, h1=50), cand("B", liq=2_000_000, h1=20)],
        None,
    )

    await token_monitor.run_token_monitor()

    strat.buy.assert_awaited_once_with(strat.conf, "0xb", 0.5, "0xpair-b", buy_tax=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["monitoring", "completed"])
async def test_strategy_never_rebuys_a_traded_token(strat, status):
    strat.held.return_value = [{"target_address": "0xA", "status": status}]
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "🚫 Nothing to buy" in summary
    assert "Found: `0`" in summary
    strat.buy.assert_not_awaited()


@pytest.mark.asyncio
async def test_strategy_looks_up_monitoring_positions(strat):
    await token_monitor.run_token_monitor()

    strat.held.assert_awaited_once_with(status=None, table="positions")


@pytest.mark.asyncio
async def test_strategy_handles_no_held_result(strat):
    strat.held.return_value = None
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "🛒 Bought: `1` (1/5 positions)" in summary


@pytest.mark.asyncio
async def test_strategy_stops_at_max_positions(strat):
    strat.settings["max_positions"] = 2
    strat.held.return_value = [
        {"target_address": "0x1", "status": "monitoring"},
        {"target_address": "0x2", "status": "monitoring"},
    ]
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "⏸️ At max positions (2/2)" in summary
    strat.buy.assert_not_awaited()


@pytest.mark.asyncio
async def test_strategy_nothing_to_buy(strat):
    strat.candidates.return_value = ([], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert summary.startswith("📈 *Token Monitor*")
    assert "Fetched: `0` pools" in summary
    assert "🚫 Nothing to buy" in summary


@pytest.mark.asyncio
async def test_strategy_shows_fetch_error(strat):
    strat.candidates.return_value = ([], "rate limited")

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "⚠️ Error: `rate limited`" in summary


@pytest.mark.asyncio
async def test_strategy_buys_best_momentum_first_up_to_free_slots(strat):
    strat.settings["max_positions"] = 3
    strat.held.return_value = [{"target_address": "0xheld", "status": "monitoring"}]
    strat.candidates.return_value = (
        [cand("A", h1=5), cand("B", h1=20), cand("C", h1=10)],
        None,
    )

    summary = (await token_monitor.run_token_monitor())["text"]

    assert [c.args[1] for c in strat.buy.await_args_list] == ["0xb", "0xc"]
    assert "Found: `3`" in summary
    assert "🛒 Bought: `2` (3/3 positions)" in summary


@pytest.mark.asyncio
async def test_strategy_keeps_going_past_rejections_to_fill_slots(strat):
    strat.settings["max_positions"] = 1
    strat.candidates.return_value = ([cand("A", h1=20), cand("B", h1=10)], None)
    strat.honeypot.side_effect = [False, True]

    summary = (await token_monitor.run_token_monitor())["text"]

    strat.buy.assert_awaited_once_with(
        strat.conf, "0xb", 0.0001, "0xpair-b", buy_tax=None
    )
    assert "🛡️ Passed: `1`" in summary
    assert "🛒 Bought: `1` (1/1 positions)" in summary


@pytest.mark.asyncio
async def test_strategy_records_successful_buy(strat):
    strat.candidates.return_value = ([cand("A", liq=500_000, h1=10.0)], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "🛒 Bought: `1` (1/5 positions)" in summary
    assert "✅ $A (+10.0% / $500,000)" in summary
    entry = {
        "target_address": "0xa",
        "pair_address": "0xpair-a",
        "pool_key": None,
        "symbol": "A",
        "network": "Base",
        "buy_tx": "0xbuytx",
        "eth_spent": 0.0001,
        "signals": None,
    }
    assert strat.metrics.await_args.args == (entry, strat.conf)
    strat.position_add.assert_awaited_once_with(
        entry, strat.metrics.return_value, "clear", True, strat.gp
    )
    strat.strat_add.assert_awaited_once_with("0xa", "0xpair-a", "A", "monitoring")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,days_ago,repick_days,picked",
    [
        ("completed", 4, 3, True),
        ("paper-closed", 4, 3, True),
        ("completed", 2, 3, False),
        ("completed", 400, 0, False),
        ("monitoring", 400, 3, False),
        ("paper", 400, 3, False),
    ],
    ids=[
        "closed-long-ago",
        "watch-closed-long-ago",
        "closed-recently",
        "off",
        "open",
        "watch-open",
    ],
)
async def test_strategy_picks_a_token_again_days_after_it_closed(
    strat, status, days_ago, repick_days, picked
):
    strat.settings["repick_days"] = repick_days
    closed = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago)
    strat.held.return_value = [
        {"target_address": "0xA", "status": status, "last_updated": closed}
    ]
    strat.candidates.return_value = ([cand("A")], None)

    await token_monitor.run_token_monitor()

    assert strat.buy.await_count == int(picked)


@pytest.mark.parametrize(
    "text, status, setup",
    [
        (
            "Honeypot (can't sell)",
            "honey-pot",
            lambda m: m.simulate.configure_mock(return_value=False),
        ),
        (
            "Couldn't Check (couldn't check the sale)",
            "sell-unchecked",
            lambda m: m.simulate.configure_mock(return_value=None),
        ),
        (
            "Honeypot (honeypot.is)",
            "honey-pot",
            lambda m: m.honeypot.configure_mock(return_value=False),
        ),
        (
            "No Data",
            "no-data",
            lambda m: m.audit.configure_mock(return_value=("clear", True, None)),
        ),
        (
            "Unverified",
            "unverified",
            lambda m: m.audit.configure_mock(
                return_value=("unverified", True, {"sell_tax": 0.0})
            ),
        ),
        (
            "High Tax (25% tax)",
            "high-tax",
            lambda m: m.audit.configure_mock(
                return_value=("clear", True, {"sell_tax": 0.25})
            ),
        ),
        (
            "Big Holder (40% in one wallet)",
            "whale",
            lambda m: m.audit.configure_mock(
                return_value=("clear", True, {"sell_tax": 0.0, "top_holder_pct": 40})
            ),
        ),
    ],
)
@pytest.mark.asyncio
async def test_strategy_rejects_unsafe_tokens(strat, text, status, setup):
    setup(strat)
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    strat.buy.assert_not_awaited()
    strat.position_add.assert_not_awaited()
    strat.strat_add.assert_awaited_once_with("0xa", "0xpair-a", "A", status)
    assert f"🚫 A — {text}" in summary
    assert "🛡️ Passed: `0`" in summary
    assert "🛒 Bought: `0`" in summary


@pytest.mark.asyncio
async def test_strategy_trusts_its_own_sale_test_when_honeypot_is_has_no_answer(strat):
    strat.honeypot.return_value = None
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "🛒 Bought: `1`" in summary
    strat.strat_add.assert_awaited_once_with("0xa", "0xpair-a", "A", "monitoring")


@pytest.mark.asyncio
async def test_strategy_no_answer_and_no_sale_test_is_unchecked(strat):
    strat.honeypot.return_value = None
    strat.simulate.return_value = None
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    strat.buy.assert_not_awaited()
    assert "🚫 A — Couldn't Check (couldn't check the sale)" in summary


@pytest.mark.asyncio
async def test_strategy_failed_buy_is_reported_and_not_recorded(strat):
    strat.buy.return_value = (None, "insufficient funds")
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "❌ A — insufficient funds" in summary
    assert "🛡️ Passed: `1`" in summary
    assert "🛒 Bought: `0`" in summary
    strat.position_add.assert_not_awaited()
    strat.strat_add.assert_not_awaited()


@pytest.mark.asyncio
async def test_strategy_one_failing_candidate_does_not_stop_the_rest(strat):
    strat.candidates.return_value = ([cand("A", h1=20), cand("B", h1=10)], None)
    strat.audit.side_effect = [RuntimeError("boom"), ("clear", True, strat.gp)]

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "⚠️ A — boom" in summary
    assert "✅ $B" in summary
    assert "🛒 Bought: `1`" in summary
    strat.capture.assert_called_once()
    strat.strat_add.assert_awaited_once_with("0xb", "0xpair-b", "B", "monitoring")


BASE_CONF = {"chain_id": 8453}


@pytest.fixture
def mon(monkeypatch):
    freeze_datetime(monkeypatch, utc(2026, 10, 18, 9), module=auto)
    monkeypatch.setattr(auto, "_PAPER_CHECKED", {})
    monkeypatch.setattr(
        auto,
        "OPTIONS",
        {
            "take_profit_percent": 50,
            "stop_loss_percent": 20,
            "rug_liq_threshold": 30,
            "trailing_stop_percent": 20,
            "trailing_start_percent": 20,
            "dead_token_hours": 1,
            "dead_token_threshold": 2.0,
            "half_sell_percent": 0,
            "max_hold_hours": 0,
        },
    )
    monkeypatch.setattr(auto, "NETWORKS", {"Base": BASE_CONF})
    monkeypatch.setattr(auto, "_NO_ENTRY_WARNED", set())

    gp = {"is_honeypot": False}
    m = SimpleNamespace(
        gp=gp,
        positions=AsyncMock(return_value=[]),
        metrics=AsyncMock(
            return_value={"price_eth": 1.0, "liq_eth": 10.0, "success": True}
        ),
        audit=AsyncMock(return_value=("clear", True, gp)),
        honeypot=AsyncMock(return_value=True),
        sell=AsyncMock(return_value=("0xsell", None)),
        update=AsyncMock(),
        completed=AsyncMock(),
        sleep=AsyncMock(),
        capture=MagicMock(),
        paper=[],
    )
    m.positions.side_effect = lambda status=None, table=None, **kw: (
        m.positions.return_value if status == "monitoring" else m.paper
    )
    monkeypatch.setattr(auto, "tokens_get_by_status", m.positions)
    monkeypatch.setattr(auto, "get_token_metrics", m.metrics)
    monkeypatch.setattr(auto, "get_security_audit", m.audit)
    monkeypatch.setattr(auto, "check_honeypot", m.honeypot)
    monkeypatch.setattr(auto, "execute_sell", m.sell)
    monkeypatch.setattr(auto, "tokens_position_update", m.update)
    monkeypatch.setattr(auto, "tokens_mark_completed", m.completed)
    monkeypatch.setattr(auto, "trade_result", AsyncMock(return_value=None))
    monkeypatch.setattr(auto, "asyncio", SimpleNamespace(sleep=m.sleep))
    monkeypatch.setattr(
        auto, "sentry_sdk", SimpleNamespace(capture_exception=m.capture)
    )
    return m


def make_position(**over):
    pos = {
        "id": 7,
        "target_address": "0xtoken",
        "network": "Base",
        "buy_tx": "0xbuy",
        "entry_price_eth": 1.0,
        "entry_liq_eth": 10.0,
        "peak_pnl_percent": 0,
        "tracked_at": datetime(2026, 10, 18, 9, tzinfo=ZoneInfo("UTC")),
        "current_sec_status": "clear",
        "is_renounced": True,
        "symbol": "TKN",
    }
    pos.update(over)
    return pos


async def run_monitor(m, pos, price=1.0, liq=10.0):
    m.positions.return_value = [pos]
    m.metrics.return_value = {"price_eth": price, "liq_eth": liq, "success": True}
    result = await auto.run_sell_monitor()
    return result["sells"] + result["losses"]


@pytest.mark.asyncio
async def test_monitor_no_positions_does_nothing(mon):
    assert await auto.run_sell_monitor() == {
        "sells": [],
        "losses": [],
        "paper": [],
    }

    assert [c.kwargs["status"] for c in mon.positions.await_args_list] == [
        "monitoring",
        "paper",
    ]
    mon.metrics.assert_not_awaited()
    mon.sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_skips_rows_that_are_not_dicts(mon):
    mon.positions.return_value = ["junk", None, make_position()]

    await auto.run_sell_monitor()

    mon.metrics.assert_awaited_once()


@pytest.mark.parametrize(
    "over, price, liq",
    [
        ({}, 1.5, 10.0),
        ({}, 0.8, 10.0),
        ({"peak_pnl_percent": 60}, 1.35, 10.0),
        ({"peak_pnl_percent": 40}, 1.15, 10.0),
        ({}, 1.0, 6.0),
        ({}, 1.0, 7.0),
        ({"tracked_at": utc(2026, 10, 18, 7)}, 1.0, 10.0),
        ({"tracked_at": utc(2026, 10, 18, 7)}, 1.01, 10.0),
    ],
    ids=[
        "take-profit",
        "stop-loss",
        "trailing-stop",
        "trailing-stop-before-take-profit",
        "rug",
        "rug-at-threshold",
        "dead-token",
        "dead-token-small-move",
    ],
)
@pytest.mark.asyncio
async def test_monitor_sells_and_completes_on_exit_signal(mon, over, price, liq):
    pos = make_position(**over)

    await run_monitor(mon, pos, price, liq)

    mon.sell.assert_awaited_once_with(BASE_CONF, pos)
    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", sell_tx="0xsell")


@pytest.mark.parametrize(
    "over, price, liq",
    [
        ({}, 1.1, 10.0),
        ({}, 1.49, 10.0),
        ({}, 0.81, 10.0),
        ({"peak_pnl_percent": 60}, 1.45, 10.0),
        ({"peak_pnl_percent": 15}, 0.9, 10.0),
        ({}, 1.0, 7.1),
        ({"tracked_at": utc(2026, 10, 18, 7), "peak_pnl_percent": 5}, 1.0, 10.0),
        ({"tracked_at": utc(2026, 10, 18, 7)}, 1.02, 10.0),
        ({"tracked_at": utc(2026, 10, 18, 7)}, 1.0, 10.3),
    ],
    ids=[
        "small-gain",
        "just-under-take-profit",
        "just-above-stop-loss",
        "trailing-not-triggered",
        "peak-below-trailing-start",
        "liq-just-above-rug",
        "old-but-had-a-peak",
        "old-but-price-moved",
        "old-but-liq-moved",
    ],
)
@pytest.mark.asyncio
async def test_monitor_holds_when_no_exit_signal(mon, over, price, liq):
    await run_monitor(mon, make_position(**over), price, liq)

    mon.sell.assert_not_awaited()
    mon.completed.assert_not_awaited()
    mon.update.assert_awaited_once()
    mon.sleep.assert_awaited_once_with(0.5)


@pytest.mark.asyncio
async def test_monitor_young_flat_position_is_not_dead(mon):
    pos = make_position(tracked_at=datetime(2026, 10, 18, 8, 30, tzinfo=timezone.utc))
    await run_monitor(mon, pos)

    mon.sell.assert_not_awaited()
    mon.completed.assert_not_awaited()


@pytest.mark.parametrize(
    "max_hold, hours, sold",
    [(24, 25, True), (24, 23, False), (0, 500, False)],
    ids=["past-max-hold", "under-max-hold", "max-hold-off"],
)
@pytest.mark.asyncio
async def test_monitor_sells_positions_held_too_long(
    mon, monkeypatch, max_hold, hours, sold
):
    monkeypatch.setitem(auto.OPTIONS, "max_hold_hours", max_hold)
    pos = make_position(tracked_at=utc(2026, 10, 18, 9) - timedelta(hours=hours))

    lines = await run_monitor(mon, pos, price=1.1)

    assert mon.sell.await_count == int(sold)
    assert any("max hold" in line for line in lines) is sold


@pytest.mark.parametrize(
    "hours, peak, price, setting, sold",
    [
        (7, 0, 0.95, 6, True),
        (7, 1.5, 1.01, 6, True),
        (5, 0, 0.95, 6, False),
        (7, 3, 0.95, 6, False),
        (7, 0, 1.03, 6, False),
        (500, 0, 0.95, 0, False),
    ],
    ids=["never-up", "barely-up", "too-soon", "was-up", "up-now", "off"],
)
@pytest.mark.asyncio
async def test_monitor_sells_a_token_that_never_went_up(
    mon, monkeypatch, hours, peak, price, setting, sold
):
    monkeypatch.setitem(auto.OPTIONS, "never_up_hours", setting)
    monkeypatch.setitem(auto.OPTIONS, "dead_token_hours", 1000)
    pos = make_position(
        tracked_at=utc(2026, 10, 18, 9) - timedelta(hours=hours),
        peak_pnl_percent=peak,
    )

    lines = await run_monitor(mon, pos, price=price)

    assert mon.sell.await_count == int(sold)
    assert any("never rose" in line for line in lines) is sold


@pytest.mark.parametrize(
    "peak, price, setting, sold",
    [
        (25, 1.01, 1, True),
        (25, 0.97, 1, True),
        (25, 1.02, 1, False),
        (15, 0.97, 1, False),
        (25, 0.97, 0, False),
    ],
    ids=["at-floor", "below-floor", "above-floor", "trailing-not-started", "off"],
)
@pytest.mark.asyncio
async def test_monitor_keeps_some_profit_once_trailing_has_started(
    mon, monkeypatch, peak, price, setting, sold
):
    monkeypatch.setitem(auto.OPTIONS, "profit_floor_percent", setting)
    monkeypatch.setitem(auto.OPTIONS, "trailing_stop_percent", 50)
    pos = make_position(peak_pnl_percent=peak)

    lines = await run_monitor(mon, pos, price=price)

    assert mon.sell.await_count == int(sold)
    assert any("kept profit" in line for line in lines) is sold


@pytest.mark.asyncio
async def test_monitor_hold_updates_position_with_fresh_values(mon):
    await run_monitor(mon, make_position(), price=1.1, liq=9.0)

    args = mon.update.await_args.args
    assert args[0] == {"price_eth": 1.1, "liq_eth": 9.0, "success": True}
    assert args[1] == 10.0
    assert args[2] == -10.0
    assert args[3:6] == ("clear", True, 7)
    assert args[6] is mon.gp


@pytest.mark.asyncio
async def test_monitor_naive_tracked_at_is_treated_as_utc(mon):
    pos = make_position(tracked_at=datetime(2026, 10, 18, 7, 0))

    await run_monitor(mon, pos)

    mon.sell.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", sell_tx="0xsell")


@pytest.mark.asyncio
async def test_monitor_missing_tracked_at_is_never_dead(mon):
    await run_monitor(mon, make_position(tracked_at=None))

    mon.sell.assert_not_awaited()
    mon.update.assert_awaited_once()


@pytest.mark.asyncio
async def test_monitor_position_without_buy_tx_is_closed_flat_without_selling(mon):
    await run_monitor(mon, make_position(buy_tx=None), price=1.5)

    mon.sell.assert_not_awaited()
    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", pnl=0)


@pytest.mark.asyncio
async def test_monitor_transfer_from_failed_closes_at_total_loss(mon):
    mon.sell.return_value = (None, "execution reverted: TRANSFER_FROM_FAILED")

    await run_monitor(mon, make_position(), price=1.5)

    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", pnl=-100)


@pytest.mark.asyncio
async def test_monitor_failed_sell_is_retried_next_cycle(mon):
    mon.sell.return_value = (None, "slippage too high")

    await run_monitor(mon, make_position(), price=1.5)

    mon.sell.assert_awaited_once()
    mon.completed.assert_not_awaited()
    mon.update.assert_awaited_once()
    mon.sleep.assert_awaited_once_with(0.5)


@pytest.mark.asyncio
async def test_monitor_unknown_honeypot_status_keeps_position(mon):
    mon.honeypot.return_value = None

    await run_monitor(mon, make_position(), price=1.1)

    mon.completed.assert_not_awaited()
    mon.update.assert_awaited_once()


@pytest.mark.asyncio
async def test_monitor_skips_a_round_when_the_pool_cant_be_read(mon):
    mon.positions.return_value = [make_position()]
    mon.metrics.return_value = {
        "price_eth": "0.000000000000000000",
        "liq_eth": "0.000000000000000000",
        "success": False,
    }

    result = await auto.run_sell_monitor()

    assert result["sells"] + result["losses"] == []
    mon.sell.assert_not_awaited()
    mon.update.assert_not_awaited()
    mon.completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_closes_position_with_no_tokens_left(mon):
    mon.sell.return_value = (None, "No token balance")

    sells = await run_monitor(mon, make_position(), price=1.5)

    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", pnl=50.0)
    assert sells == ["📝 $TKN · no tokens left, closed · +50.00%"]


@pytest.mark.asyncio
async def test_monitor_pending_sell_on_rug_stays_open(mon):
    mon.sell.return_value = (None, "PENDING")

    await run_monitor(mon, make_position(), liq=5.0)

    mon.completed.assert_not_awaited()
    mon.update.assert_awaited_once()


@pytest.mark.asyncio
async def test_monitor_failed_sell_on_rug_closes_at_total_loss(mon):
    mon.sell.return_value = (None, "slippage too high")

    await run_monitor(mon, make_position(), liq=5.0)

    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", pnl=-100)


@pytest.mark.parametrize(
    "setup",
    [
        lambda m: m.honeypot.configure_mock(return_value=False),
        lambda m: m.gp.update(is_honeypot=True),
    ],
    ids=["honeypot-check-fails", "audit-flags-honeypot"],
)
@pytest.mark.asyncio
async def test_monitor_honeypot_tries_to_sell_first(mon, setup):
    setup(mon)

    sells = await run_monitor(mon, make_position(), price=1.1)

    mon.sell.assert_awaited_once()
    mon.update.assert_awaited_once()
    mon.completed.assert_awaited_once_with("0xtoken", sell_tx="0xsell")
    assert sells == ["☠️ $TKN · honeypot flagged, sold · +10.00%"]


@pytest.mark.asyncio
async def test_monitor_honeypot_unsellable_closes_at_total_loss(mon):
    mon.honeypot.return_value = False
    mon.sell.return_value = (None, "execution reverted")

    sells = await run_monitor(mon, make_position(), price=1.1)

    mon.completed.assert_awaited_once_with("0xtoken", pnl=-100)
    assert sells == ["☠️ $TKN · honeypot detected · -100%"]


@pytest.mark.asyncio
async def test_monitor_honeypot_pending_sell_stays_open(mon):
    mon.honeypot.return_value = False
    mon.sell.return_value = (None, "PENDING")

    assert await run_monitor(mon, make_position(), price=1.1) == []
    mon.completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_honeypot_with_no_tokens_left_closes_at_pnl(mon):
    mon.honeypot.return_value = False
    mon.sell.return_value = (None, "No token balance")

    await run_monitor(mon, make_position(), price=1.1)

    mon.completed.assert_awaited_once_with("0xtoken", pnl=10.0)


@pytest.mark.asyncio
async def test_monitor_honeypot_without_buy_tx_is_not_sold(mon):
    mon.honeypot.return_value = False

    await run_monitor(mon, make_position(buy_tx=None), price=1.1)

    mon.sell.assert_not_awaited()
    mon.completed.assert_awaited_once_with("0xtoken", pnl=-100)


@pytest.mark.asyncio
async def test_monitor_ignores_honeypot_flag_if_it_was_one_at_entry(mon):
    mon.honeypot.return_value = False

    await run_monitor(mon, make_position(entry_sec_status="honey-pot"), price=1.1)

    mon.completed.assert_not_awaited()
    mon.update.assert_awaited_once()


@pytest.mark.asyncio
async def test_monitor_security_failure_falls_back_to_stored_status(mon):
    mon.audit.side_effect = RuntimeError("goplus down")

    await run_monitor(mon, make_position(), price=1.1)

    mon.capture.assert_called_once()
    mon.completed.assert_not_awaited()
    args = mon.update.await_args.args
    assert args[3:6] == ("clear", True, 7)
    assert args[6] is None


@pytest.mark.parametrize(
    "over",
    [{"entry_price_eth": 0}, {"entry_liq_eth": 0}, {"entry_price_eth": -1}],
)
@pytest.mark.asyncio
async def test_monitor_skips_positions_with_invalid_entry(mon, over):
    await run_monitor(mon, make_position(**over))

    mon.update.assert_not_awaited()
    mon.sell.assert_not_awaited()
    mon.completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_reports_unparseable_entry_values(mon):
    await run_monitor(mon, make_position(entry_price_eth=None))

    mon.capture.assert_called_once()
    mon.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_one_failing_position_does_not_stop_the_rest(mon):
    mon.positions.return_value = [make_position(id=1), make_position(id=2)]
    mon.metrics.side_effect = [
        RuntimeError("rpc down"),
        {"price_eth": 1.0, "liq_eth": 10.0, "success": True},
    ]

    await auto.run_sell_monitor()

    mon.capture.assert_called_once()
    mon.update.assert_awaited_once()
    assert mon.update.await_args.args[5] == 2


@pytest.mark.parametrize(
    "over, price, liq, expected",
    [
        ({}, 1.5, 10.0, "$TKN · take-profit · +50.00%"),
        ({}, 0.8, 10.0, "$TKN · stop-loss · -20.00%"),
        (
            {"peak_pnl_percent": 60},
            1.35,
            10.0,
            "$TKN · trailing-stop · +35.00%",
        ),
        ({}, 1.0, 6.0, "$TKN · rug · +0.00%"),
        (
            {"tracked_at": utc(2026, 10, 18, 7)},
            1.0,
            10.0,
            "$TKN · dead token · +0.00%",
        ),
    ],
    ids=["take-profit", "stop-loss", "trailing-stop", "rug", "dead-token"],
)
@pytest.mark.asyncio
async def test_monitor_reports_each_sale_with_reason_and_pnl(
    mon, over, price, liq, expected
):
    assert await run_monitor(mon, make_position(**over), price, liq) == [expected]


@pytest.mark.asyncio
async def test_monitor_records_and_reports_real_pnl(mon, monkeypatch):
    real = {"eth_spent": 0.0000108, "eth_received": 0.0000081, "pnl": -25.0}
    trade = AsyncMock(return_value=real)
    monkeypatch.setattr(auto, "trade_result", trade)

    closed = await run_monitor(mon, make_position(), price=1.5)

    trade.assert_awaited_once_with(BASE_CONF, "0xbuy", "0xsell", earlier_eth=None)
    mon.completed.assert_awaited_once_with("0xtoken", sell_tx="0xsell", **real)
    assert closed == ["$TKN · take-profit · -25.00%"]


@pytest.mark.asyncio
async def test_sell_all_records_real_result_for_open_positions(seller, monkeypatch):
    real = {"eth_spent": 0.0000108, "eth_received": 0.0000081, "pnl": -25.0}
    monkeypatch.setattr(auto, "trade_result", AsyncMock(return_value=real))
    seller.positions.return_value = [held("OPEN", "0xopen", "monitoring")]

    await auto.run_sell_all()

    seller.completed.assert_awaited_once_with("0xopen", sell_tx="0xsell", **real)


@pytest.mark.asyncio
async def test_monitor_reports_nothing_when_holding(mon):
    assert await run_monitor(mon, make_position(), price=1.1) == []


@pytest.mark.asyncio
async def test_monitor_reports_honeypot_close(mon):
    mon.honeypot.return_value = False
    mon.sell.return_value = (None, "execution reverted")

    closed = await run_monitor(mon, make_position(), price=1.1)

    assert closed == ["☠️ $TKN · honeypot detected · -100%"]


@pytest.mark.asyncio
async def test_monitor_reports_unsellable_close(mon):
    mon.sell.return_value = (None, "execution reverted: TRANSFER_FROM_FAILED")

    closed = await run_monitor(mon, make_position(), price=1.5)

    assert closed == ["💀 $TKN · unsellable · -100%"]


@pytest.mark.asyncio
async def test_monitor_reports_failed_sell_on_rug(mon):
    mon.sell.return_value = (None, "slippage too high")

    closed = await run_monitor(mon, make_position(), liq=5.0)

    assert closed == ["🚨 $TKN · rug, sell failed · -100%"]


@pytest.mark.asyncio
async def test_monitor_failed_sell_is_not_reported_until_it_closes(mon):
    mon.sell.return_value = (None, "slippage too high")

    assert await run_monitor(mon, make_position(), price=1.5) == []


@pytest.mark.asyncio
async def test_monitor_reports_position_without_buy_tx(mon):
    closed = await run_monitor(mon, make_position(buy_tx=None), price=1.5)

    assert closed == ["📝 $TKN · take-profit, no buy tx · 0%"]


@pytest.mark.asyncio
async def test_monitor_missing_symbol_shows_placeholder(mon):
    pos = make_position()
    pos.pop("symbol")

    assert await run_monitor(mon, pos, price=1.5) == ["$??? · take-profit · +50.00%"]


@pytest.mark.asyncio
async def test_monitor_reports_several_closes_in_one_run(mon):
    mon.positions.return_value = [
        make_position(id=1, symbol="AAA"),
        make_position(id=2, symbol="BBB"),
    ]
    mon.metrics.side_effect = [
        {"price_eth": 1.5, "liq_eth": 10.0, "success": True},
        {"price_eth": 0.8, "liq_eth": 10.0, "success": True},
    ]

    result = await auto.run_sell_monitor()

    assert result["sells"] == ["$AAA · take-profit · +50.00%"]
    assert result["losses"] == ["$BBB · stop-loss · -20.00%"]


@pytest.mark.asyncio
async def test_strategy_escapes_symbol_in_buy_line(strat):
    strat.candidates.return_value = ([cand("MY_TOKEN", liq=500_000, h1=10.0)], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert r"✅ $MY\_TOKEN (+10.0% / $500,000)" in summary
    strat.strat_add.assert_awaited_once_with(
        "0xmy_token", "0xpair-my_token", "MY_TOKEN", "monitoring"
    )


@pytest.mark.asyncio
async def test_strategy_escapes_failed_buy_error(strat):
    strat.buy.return_value = (None, "execution reverted: TRANSFER_FROM_FAILED")
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert r"❌ A — execution reverted: TRANSFER\_FROM\_FAILED" in summary


@pytest.mark.asyncio
async def test_strategy_escapes_rejection_reason(strat):
    strat.audit.return_value = ("is_proxy", True, {"sell_tax": 0.0})
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert r"🚫 A — is\_proxy" in summary


@pytest.mark.asyncio
async def test_monitor_escapes_symbol(mon):
    closed = await run_monitor(mon, make_position(symbol="MY_TOKEN"), price=1.5)

    assert closed == [r"$MY\_TOKEN · take-profit · +50.00%"]


@pytest.fixture
def seller(monkeypatch):
    monkeypatch.setattr(auto, "NETWORKS", {"Base": BASE_CONF})
    m = SimpleNamespace(
        positions=AsyncMock(return_value=[]),
        sell=AsyncMock(return_value=("0xsell", None)),
        completed=AsyncMock(),
        capture=MagicMock(),
    )
    monkeypatch.setattr(auto, "tokens_get_by_status", m.positions)
    monkeypatch.setattr(auto, "execute_sell", m.sell)
    monkeypatch.setattr(auto, "tokens_mark_completed", m.completed)
    monkeypatch.setattr(auto, "trade_result", AsyncMock(return_value=None))
    monkeypatch.setattr(
        auto, "sentry_sdk", SimpleNamespace(capture_exception=m.capture)
    )
    return m


def held(symbol, addr, status="completed"):
    return {
        "symbol": symbol,
        "target_address": addr,
        "network": "Base",
        "status": status,
    }


@pytest.mark.asyncio
async def test_sell_all_looks_only_at_open_positions(seller):
    await auto.run_sell_all()

    seller.positions.assert_awaited_once_with(status="monitoring", table="positions")


@pytest.mark.asyncio
async def test_sell_all_nothing_to_sell(seller):
    assert await auto.run_sell_all() == (
        "💼 *Sell All*\n\nNothing left in the wallet to sell."
    )


@pytest.mark.asyncio
async def test_sell_all_sells_each_token_once_and_skips_dust(seller):
    seller.positions.return_value = [
        held("AAA", "0xa", "monitoring"),
        held("AAA", "0xA"),
        held("BBB", "0xb"),
        held("CCC", "0xc"),
    ]
    seller.sell.side_effect = [
        ("0xsell", None),
        (None, "dust"),
        (None, "No token balance"),
    ]

    result = await auto.run_sell_all()

    assert seller.sell.await_count == 3
    for call in seller.sell.await_args_list:
        assert call.kwargs == {"skip_dust": True}
    assert result == (
        "💼 *Sell All*\n\n✅ $AAA sold\n🧹 $BBB — worth less than the gas"
    )


@pytest.mark.asyncio
async def test_sell_all_completes_each_position_it_sells(seller):
    seller.positions.return_value = [held("OPEN", "0xopen", "monitoring")]

    await auto.run_sell_all()

    seller.completed.assert_awaited_once_with("0xopen", sell_tx="0xsell")


@pytest.mark.asyncio
async def test_sell_all_reports_failures_and_carries_on(seller):
    seller.positions.return_value = [
        held("MY_TOKEN", "0xa"),
        held("BBB", "0xb"),
        held("CCC", "0xc"),
    ]
    seller.sell.side_effect = [
        (None, "SELL_REVERTED"),
        RuntimeError("rpc down"),
        ("0xsell", None),
    ]

    result = await auto.run_sell_all()

    seller.capture.assert_called_once()
    assert "✅ $CCC sold" in result
    assert r"❌ $MY\_TOKEN — SELL\_REVERTED" in result
    assert "❌ $BBB — rpc down" in result


@pytest.mark.asyncio
async def test_monitor_warns_once_about_position_with_no_entry_price(mon):
    pos = make_position(entry_price_eth=0)

    first = await run_monitor(mon, pos)
    second = await run_monitor(mon, pos)

    assert first == ["⚠️ $TKN · no entry price, not monitored — sell or remove it"]
    assert second == []
    mon.sell.assert_not_awaited()
    mon.completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_monitor_warns_separately_for_each_position(mon):
    mon.positions.return_value = [
        make_position(id=1, symbol="AAA", entry_liq_eth=0),
        make_position(id=2, symbol="BBB", entry_price_eth=0),
    ]

    closed = (await auto.run_sell_monitor())["sells"]

    assert [line.split(" ·")[0] for line in closed] == ["⚠️ $AAA", "⚠️ $BBB"]


@pytest.fixture
def halves(mon, monkeypatch):
    auto.OPTIONS["half_sell_percent"] = 30
    trade = AsyncMock(
        return_value={"eth_spent": 0.00001, "eth_received": 0.0000065, "pnl": -35.0}
    )
    monkeypatch.setattr(auto, "trade_result", trade)
    mon.trade = trade
    return mon


@pytest.mark.asyncio
async def test_half_is_sold_once_the_gain_is_reached(halves):
    pos = make_position()

    sells = await run_monitor(halves, pos, price=1.35)

    halves.sell.assert_awaited_once_with(BASE_CONF, pos, half=True)
    assert halves.update.await_args.kwargs == {
        "half_eth": 0.0000065,
        "eth_spent": 0.00001,
    }
    halves.completed.assert_not_awaited()
    assert sells == ["$TKN · sold half · +35.00%"]


@pytest.mark.asyncio
async def test_take_profit_still_sells_everything(halves):
    pos = make_position()

    await run_monitor(halves, pos, price=1.6)

    halves.sell.assert_awaited_once_with(BASE_CONF, pos)
    halves.completed.assert_awaited_once()


@pytest.mark.asyncio
async def test_half_is_only_sold_once(halves):
    await run_monitor(
        halves, make_position(half_eth=0.0000065, peak_pnl_percent=35), price=1.35
    )

    halves.sell.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_rest_sells_at_break_even_and_counts_both_halves(halves):
    pos = make_position(half_eth=Decimal("0.0000065"), peak_pnl_percent=35)

    sells = await run_monitor(halves, pos, price=0.99)

    halves.sell.assert_awaited_once_with(BASE_CONF, pos)
    halves.trade.assert_awaited_once_with(
        BASE_CONF, "0xbuy", "0xsell", earlier_eth=Decimal("0.0000065")
    )
    assert sells == ["$TKN · break-even · -35.00%"]


@pytest.mark.asyncio
async def test_a_rug_after_half_keeps_what_the_half_brought_back(halves):
    halves.sell.return_value = (None, "execution reverted")
    pos = make_position(
        half_eth=Decimal("0.0000065"), eth_spent=Decimal("0.00001"), peak_pnl_percent=35
    )

    sells = await run_monitor(halves, pos, price=1.0, liq=1.0)

    halves.trade.assert_awaited_once_with(
        BASE_CONF, "0xbuy", earlier_eth=Decimal("0.0000065")
    )
    halves.completed.assert_awaited_once_with(
        "0xtoken", eth_spent=0.00001, eth_received=0.0000065, pnl=-35.0
    )
    assert sells == ["🚨 $TKN · rug, sell failed · -35%"]


@pytest.mark.asyncio
async def test_a_trade_that_cannot_be_sold_still_counts_what_it_cost(mon, monkeypatch):
    cost = {"eth_spent": 0.00001, "eth_received": 0, "pnl": -100.0}
    monkeypatch.setattr(auto, "trade_result", AsyncMock(return_value=cost))
    mon.sell.return_value = (None, "execution reverted")

    sells = await run_monitor(mon, make_position(), price=1.0, liq=1.0)

    mon.completed.assert_awaited_once_with("0xtoken", **cost)
    assert sells == ["🚨 $TKN · rug, sell failed · -100%"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "created_at,min_age,bought",
    [
        ("2024-01-01T00:00:00Z", 24, True),
        (None, 24, False),
        ("young", 24, False),
        ("young", 0, True),
    ],
    ids=["old-pool", "unknown-age", "young-pool", "age-check-off"],
)
async def test_strategy_skips_pools_younger_than_the_minimum_age(
    strat, created_at, min_age, bought
):
    if created_at == "young":
        created_at = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
    strat.settings["min_pool_age_hours"] = min_age
    strat.candidates.return_value = ([cand("A", created_at=created_at)], None)

    await token_monitor.run_token_monitor()

    assert strat.buy.await_count == int(bought)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pool,status,text",
    [
        ({"success": False}, "metrics-rejected", "pool can't be read"),
        ({"success": True, "liq_eth": 0.0026}, "low-liquidity", "$16 in the pool"),
    ],
)
async def test_strategy_checks_the_pool_on_chain_before_buying(
    strat, pool, status, text
):
    strat.metrics.return_value = pool
    strat.candidates.return_value = ([cand("A")], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    strat.buy.assert_not_awaited()
    strat.strat_add.assert_awaited_once_with("0xa", "0xpair-a", "A", status)
    assert text in summary


@pytest.mark.asyncio
async def test_strategy_records_each_run_for_the_health_check(strat):
    strat.candidates.return_value = (
        [cand("A"), cand("B")],
        "fetch failed (status 429)",
    )

    await token_monitor.run_token_monitor()

    assert token_monitor.MONITOR_RUN["fetched"] == 2
    assert token_monitor.MONITOR_RUN["error"] == "fetch failed (status 429)"


def quoting(mon, worth_eth):
    async def sell(conf, pos, **kwargs):
        if kwargs.get("quote"):
            return (
                (None, "no route")
                if worth_eth is None
                else (int(worth_eth * 1e18), None)
            )
        return ("0xsell", None)

    mon.sell.side_effect = sell


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "price,worth,sold",
    [
        (2.5, 0.001, False),
        (1.0, 0.002, True),
        (1.6, None, True),
        (1.0, None, False),
    ],
    ids=[
        "price-spike-but-sale-is-flat",
        "sale-doubles",
        "no-quote-uses-price",
        "no-quote-flat",
    ],
)
async def test_sell_rules_use_what_a_sale_would_really_return(mon, price, worth, sold):
    quoting(mon, worth)

    await run_monitor(mon, make_position(eth_spent=0.001), price=price)

    real_sells = [c for c in mon.sell.await_args_list if not c.kwargs.get("quote")]
    assert bool(real_sells) is sold


@pytest.mark.asyncio
async def test_a_watch_pick_is_followed_but_never_sold(mon):
    quoting(mon, 0.002)
    mon.positions.return_value = []
    mon.paper = [make_position(status="paper", eth_spent=0.001, decimals=18)]
    mon.metrics.return_value = {"price_eth": 1.0, "liq_eth": 10.0, "success": True}

    result = await auto.run_sell_monitor()

    quote = mon.sell.await_args_list[0]
    assert quote.kwargs == {"quote": True, "amount": 10**15}
    assert all(c.kwargs.get("quote") for c in mon.sell.await_args_list)
    mon.completed.assert_awaited_once()
    args = mon.completed.await_args
    assert args.kwargs["status"] == "paper-closed"
    assert args.kwargs["eth_received"] == pytest.approx(0.002)
    assert result["paper"] == ["$TKN · take-profit · +100.00%"]


@pytest.mark.asyncio
async def test_a_watch_pick_is_checked_every_few_minutes(mon, monkeypatch):
    quoting(mon, 0.001)
    mon.positions.return_value = []
    mon.paper = [make_position(status="paper", eth_spent=0.001, decimals=18)]
    mon.metrics.return_value = {"price_eth": 1.0, "liq_eth": 10.0, "success": True}
    clock = [1000.0]
    monkeypatch.setattr(auto.time, "monotonic", lambda: clock[0])

    await auto.run_sell_monitor()
    clock[0] += 60
    await auto.run_sell_monitor()
    assert mon.metrics.await_count == 1

    clock[0] += auto.PAPER_CHECK_SECONDS
    await auto.run_sell_monitor()
    assert mon.metrics.await_count == 2


@pytest.mark.asyncio
async def test_closed_positions_are_forgotten(mon):
    auto._PAPER_CHECKED.update({1: 0.0, 99: 0.0})
    auto._NO_ENTRY_WARNED.update({1, 98})
    mon.positions.return_value = [make_position(id=1)]

    await auto.run_sell_monitor()

    assert set(auto._PAPER_CHECKED) <= {1}
    assert auto._NO_ENTRY_WARNED <= {1}


@pytest.mark.asyncio
async def test_a_watch_pick_records_a_half_sale_then_counts_both_halves(mon):
    auto.OPTIONS["half_sell_percent"] = 30
    quoting(mon, 0.00135)
    mon.positions.return_value = []
    mon.paper = [make_position(status="paper", eth_spent=0.001, decimals=18)]

    result = await auto.run_sell_monitor()

    assert mon.update.await_args.kwargs["half_eth"] == pytest.approx(0.000675)
    assert result["paper"] == ["$TKN · would sell half · +35.00%"]
    mon.completed.assert_not_awaited()


@pytest.mark.asyncio
async def test_strategy_buys_established_tokens_with_owner_controls(strat):
    strat.audit.return_value = ("owner-controls", True, strat.gp)
    strat.candidates.return_value = ([cand("A", liq=500_000, h1=10.0)], None)

    summary = (await token_monitor.run_token_monitor())["text"]

    assert "🛒 Bought: `1` (1/5 positions)" in summary
    strat.strat_add.assert_awaited_once_with("0xa", "0xpair-a", "A", "monitoring")


V4_POOL = "0x" + "cd" * 32
CLANKER = "0xb429d62f8f3bffb98cdb9569533ea23bf0ba28cc"


def v4_key(hook):
    return f"0x{'0' * 40},0xv,0,60,{hook}"


@pytest.fixture
def v4(monkeypatch, strat):
    m = SimpleNamespace(
        key=AsyncMock(return_value=v4_key(CLANKER)),
        round_trip=AsyncMock(return_value=True),
        buy=AsyncMock(return_value=("0xv4buy", None)),
    )
    monkeypatch.setattr(token_monitor, "pool_key_for", m.key)
    monkeypatch.setattr(token_monitor, "simulate_v4", m.round_trip)
    monkeypatch.setattr(token_monitor, "execute_v4_buy", m.buy)
    strat.candidates.return_value = (
        [{**cand("V"), "pair_addr": V4_POOL, "v4": True}],
        None,
    )
    return m


@pytest.mark.asyncio
async def test_a_v4_pool_is_checked_by_round_trip_and_bought_through_v4(strat, v4):
    await token_monitor.run_token_monitor()

    v4.key.assert_awaited_once_with(strat.conf, V4_POOL, "2024-01-01T00:00:00Z")
    v4.round_trip.assert_awaited_once_with(strat.conf, v4_key(CLANKER), "0xv", 0.0001)
    strat.simulate.assert_not_awaited()
    v4.buy.assert_awaited_once_with(
        strat.conf, v4_key(CLANKER), "0xv", 0.0001, buy_tax=None
    )
    strat.buy.assert_not_awaited()
    assert strat.position_add.await_args.args[0]["pool_key"] == v4_key(CLANKER)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key,status",
    [(None, "metrics-rejected"), (v4_key("0x" + "77" * 20), "unknown-hook")],
    ids=["pool-not-found", "unknown-hook"],
)
async def test_a_v4_pool_it_cant_trust_is_rejected(strat, v4, key, status):
    v4.key.return_value = key

    await token_monitor.run_token_monitor()

    v4.buy.assert_not_awaited()
    strat.strat_add.assert_awaited_once_with("0xv", V4_POOL, "V", status)
    strat.metrics.assert_not_awaited()
    strat.audit.assert_not_awaited()
    v4.round_trip.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_failed_v4_round_trip_is_a_honeypot(strat, v4):
    v4.round_trip.return_value = False

    await token_monitor.run_token_monitor()

    v4.buy.assert_not_awaited()
    strat.strat_add.assert_awaited_once_with("0xv", V4_POOL, "V", "honey-pot")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [(ConnectionError("All RPC endpoints failed"), False), (KeyError("x"), True)],
    ids=["rpc-down", "our-bug"],
)
async def test_a_position_that_cant_be_checked_reports_only_bugs(
    mon, caplog, error, sentry
):
    mon.positions.return_value = [make_position()]
    mon.metrics.side_effect = error

    await auto.run_sell_monitor()

    assert mon.capture.called is sentry
    assert ("[RPC]" in caplog.text) is not sentry


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [(ConnectionError("All RPC endpoints failed"), False), (KeyError("x"), True)],
    ids=["rpc-down", "our-bug"],
)
async def test_a_buy_that_fails_reports_only_bugs(strat, caplog, error, sentry):
    strat.candidates.return_value = ([cand("EDGE")], None)
    strat.buy.side_effect = error

    result = await token_monitor.run_token_monitor()

    assert len(result["failed"]) == 1
    assert strat.capture.called is sentry
    assert ("[RPC]" in caplog.text) is not sentry
