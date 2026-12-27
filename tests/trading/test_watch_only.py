from unittest.mock import AsyncMock

import pytest

import crypto_scanner.w3.trade as trade
from crypto_scanner.settings import OPTIONS, SETTINGS
from crypto_scanner.trading import token_monitor

PAIR = {
    "target_address": "0x" + "aa" * 20,
    "pair_address": "0x" + "bb" * 20,
    "network": "Base",
    "symbol": "TKN",
}


@pytest.fixture
def watch_only():
    OPTIONS.update(mode=1)


@pytest.mark.asyncio
async def test_buys_are_refused_before_touching_the_chain(monkeypatch, watch_only):
    opened = AsyncMock()
    monkeypatch.setattr(trade, "open_w3", opened)

    tx, error = await trade.execute_buy({"chain_id": 8453}, PAIR["target_address"], 1)

    assert (tx, error) == (None, trade.WATCH_ONLY)
    opened.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_strategy_watches_instead_of_buying(monkeypatch, watch_only):
    monkeypatch.setattr(token_monitor, "NETWORKS", {"Base": {"chain_id": 8453}})
    monkeypatch.setattr(
        token_monitor, "tokens_get_by_status", AsyncMock(return_value=[])
    )
    monkeypatch.setattr(
        token_monitor,
        "fetch_candidates",
        AsyncMock(
            return_value=(
                [
                    {
                        "token_addr": PAIR["target_address"],
                        "pair_addr": PAIR["pair_address"],
                        "symbol": "TKN",
                        "liq_usd": 500_000.0,
                        "change_h1": 9.0,
                        "created_at": "2024-01-01T00:00:00Z",
                    }
                ],
                None,
            )
        ),
    )
    monkeypatch.setattr(
        token_monitor,
        "get_security_audit",
        AsyncMock(return_value=("clear", True, {"sell_tax": 0})),
    )
    monkeypatch.setattr(token_monitor, "check_honeypot", AsyncMock(return_value=True))
    monkeypatch.setattr(token_monitor, "simulate_sell", AsyncMock(return_value=True))
    monkeypatch.setattr(
        token_monitor,
        "get_token_metrics",
        AsyncMock(return_value={"liq_eth": 1000.0, "success": True}),
    )
    monkeypatch.setattr(
        token_monitor, "fetch_eth_usd_price", AsyncMock(return_value=3000.0)
    )
    added = AsyncMock()
    monkeypatch.setattr(token_monitor, "tokens_checked_add", added)
    paper = AsyncMock()
    monkeypatch.setattr(token_monitor, "tokens_position_add", paper)
    buy = AsyncMock()
    monkeypatch.setattr(token_monitor, "execute_buy", buy)

    result = await token_monitor.run_token_monitor()

    buy.assert_not_awaited()
    added.assert_awaited_once_with(
        PAIR["target_address"], PAIR["pair_address"], "TKN", "watched"
    )
    assert "would buy" in result["text"] and not result["failed"]


@pytest.mark.asyncio
async def test_the_strategy_only_mentions_each_watched_token_once(
    monkeypatch, watch_only
):
    monkeypatch.setattr(token_monitor, "NETWORKS", {"Base": {"chain_id": 8453}})

    async def by_status(status, table):
        if table == "positions":
            return [
                {"target_address": PAIR["target_address"].upper(), "status": "paper"}
            ]
        return []

    monkeypatch.setattr(token_monitor, "tokens_get_by_status", by_status)
    monkeypatch.setattr(
        token_monitor,
        "fetch_candidates",
        AsyncMock(
            return_value=(
                [
                    {
                        "token_addr": PAIR["target_address"],
                        "pair_addr": PAIR["pair_address"],
                        "symbol": "TKN",
                        "liq_usd": 500_000.0,
                        "change_h1": 9.0,
                        "created_at": "2024-01-01T00:00:00Z",
                    }
                ],
                None,
            )
        ),
    )
    audit_call = AsyncMock()
    monkeypatch.setattr(token_monitor, "get_security_audit", audit_call)

    result = await token_monitor.run_token_monitor()

    audit_call.assert_not_awaited()
    assert result.get("watched", []) == []
    assert "Nothing to buy" in result["text"]


@pytest.mark.asyncio
async def test_with_trading_on_watched_tokens_can_be_bought(monkeypatch):
    calls = []

    async def by_status(status, table):
        calls.append((status, table))
        return []

    monkeypatch.setattr(token_monitor, "NETWORKS", {"Base": {"chain_id": 8453}})
    monkeypatch.setattr(token_monitor, "tokens_get_by_status", by_status)
    monkeypatch.setattr(
        token_monitor, "fetch_candidates", AsyncMock(return_value=([], None))
    )

    await token_monitor.run_token_monitor()

    assert ("watched", "tokens") not in calls


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["execute_buy", "execute_sell"])
async def test_test_mode_refuses_every_trade(monkeypatch, name):
    OPTIONS.update(new_mode=2, mode=2)
    monkeypatch.setattr(SETTINGS, "test_mode", True)
    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    opened = AsyncMock()
    monkeypatch.setattr(trade, "open_w3", opened)

    args = (PAIR["target_address"], 1) if name == "execute_buy" else (dict(PAIR),)
    tx, error = await getattr(trade, name)({"chain_id": 8453}, *args)

    assert (tx, error) == (None, trade.OFF)
    opened.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_sell_without_a_key_is_refused(monkeypatch):
    monkeypatch.setattr(SETTINGS, "private_key", None)
    opened = AsyncMock()
    monkeypatch.setattr(trade, "open_w3", opened)

    tx, error = await trade.execute_sell({"chain_id": 8453}, dict(PAIR))

    assert (tx, error) == (None, trade.NO_KEY)
    opened.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,refused",
    [(0, True), (1, False), (2, False)],
)
async def test_selling_runs_unless_the_monitor_is_off(monkeypatch, mode, refused):
    OPTIONS.update(mode=mode)
    opened = AsyncMock(side_effect=RuntimeError("reached the chain"))
    monkeypatch.setattr(trade, "open_w3", opened)

    if refused:
        assert await trade.execute_sell({"chain_id": 8453}, dict(PAIR)) == (
            None,
            trade.OFF,
        )
        opened.assert_not_awaited()
    else:
        with pytest.raises(RuntimeError, match="reached the chain"):
            await trade.execute_sell({"chain_id": 8453}, dict(PAIR))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,error", [(2, None), (1, "Watch mode: no buys")])
async def test_the_monitor_buys_only_when_live(monkeypatch, mode, error):
    OPTIONS.update(mode=mode)
    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    opened = AsyncMock(side_effect=RuntimeError("reached the chain"))
    monkeypatch.setattr(trade, "open_w3", opened)

    if error is None:
        with pytest.raises(RuntimeError, match="reached the chain"):
            await trade.execute_buy({"chain_id": 8453}, PAIR["target_address"], 1)
    else:
        assert await trade.execute_buy(
            {"chain_id": 8453}, PAIR["target_address"], 1
        ) == (None, error)
        opened.assert_not_awaited()


@pytest.fixture
def one_candidate(monkeypatch, watch_only):
    monkeypatch.setattr(token_monitor, "NETWORKS", {"Base": {"chain_id": 8453}})
    monkeypatch.setattr(
        token_monitor,
        "fetch_candidates",
        AsyncMock(
            return_value=(
                [
                    {
                        "token_addr": PAIR["target_address"],
                        "pair_addr": PAIR["pair_address"],
                        "symbol": "TKN",
                        "liq_usd": 500_000.0,
                        "change_h1": 9.0,
                        "created_at": "2024-01-01T00:00:00Z",
                    }
                ],
                None,
            )
        ),
    )
    monkeypatch.setattr(
        token_monitor, "fetch_eth_usd_price", AsyncMock(return_value=3000.0)
    )
    monkeypatch.setattr(token_monitor, "tokens_checked_add", AsyncMock())
    paper = AsyncMock()
    monkeypatch.setattr(token_monitor, "tokens_position_add", paper)
    return paper


@pytest.mark.asyncio
async def test_watch_stops_at_max_positions_like_live(monkeypatch, one_candidate):
    OPTIONS.update(max_positions=2)
    monkeypatch.setattr(
        token_monitor,
        "tokens_get_by_status",
        AsyncMock(
            return_value=[
                {"status": "paper", "target_address": "0x1"},
                {"status": "paper", "target_address": "0x2"},
                {"status": "monitoring", "target_address": "0x3"},
            ]
        ),
    )

    result = await token_monitor.run_token_monitor()

    one_candidate.assert_not_awaited()
    assert "At max positions (2/2)" in result["text"]


@pytest.mark.asyncio
async def test_a_check_error_in_watch_is_not_a_failed_buy(monkeypatch, one_candidate):
    monkeypatch.setattr(
        token_monitor, "tokens_get_by_status", AsyncMock(return_value=[])
    )
    monkeypatch.setattr(
        token_monitor,
        "get_token_metrics",
        AsyncMock(side_effect=ValueError("bad pool")),
    )
    monkeypatch.setattr(
        token_monitor, "sentry_sdk", type("S", (), {"capture_exception": print})
    )

    result = await token_monitor.run_token_monitor()

    assert result["failed"] == [] and "bad pool" in result["text"]
