from unittest.mock import AsyncMock, MagicMock

import pytest

import crypto_scanner.trading.trending as trending
import crypto_scanner.w3.audit as audit
import crypto_scanner.w3.trade as trade
from crypto_scanner.settings import OPTIONS, SETTINGS

PAIR = {
    "target_address": "0x" + "aa" * 20,
    "pair_address": "0x" + "bb" * 20,
    "network": "Base",
    "symbol": "TKN",
}


@pytest.fixture
def watch_only():
    OPTIONS.update(new_mode=1, trending_mode=1)


@pytest.mark.asyncio
async def test_buys_are_refused_before_touching_the_chain(monkeypatch, watch_only):
    opened = AsyncMock()
    monkeypatch.setattr(trade, "open_w3", opened)

    tx, error = await trade.execute_buy({"chain_id": 8453}, PAIR["target_address"], 1)

    assert (tx, error) == (None, trade.WATCH_ONLY)
    opened.assert_not_awaited()


@pytest.fixture
def passing_audit(monkeypatch):
    contract = MagicMock()
    contract.functions.balanceOf.return_value.call = AsyncMock(return_value=5 * 10**18)
    w3 = MagicMock()
    w3.eth.contract.return_value = contract
    monkeypatch.setattr(audit, "open_w3", AsyncMock(return_value=w3))
    monkeypatch.setattr(
        audit,
        "get_security_audit",
        AsyncMock(
            return_value=(
                "clear",
                True,
                {"lp_locked_pct": 100, "buy_tax": 0, "sell_tax": 0},
            )
        ),
    )
    monkeypatch.setattr(audit, "check_honeypot", AsyncMock(return_value=True))
    monkeypatch.setattr(audit, "simulate_sell", AsyncMock(return_value=True))
    monkeypatch.setattr(
        audit,
        "get_token_metrics",
        AsyncMock(return_value={"success": True, "ratio": 50}),
    )
    monkeypatch.setattr(audit, "pool_kind", AsyncMock(return_value=(None, None, None)))
    marks = AsyncMock()
    monkeypatch.setattr(audit, "tokens_mark_audit_complete", marks)
    monkeypatch.setattr(audit, "tokens_mark_for_retry", AsyncMock())
    buy = AsyncMock()
    monkeypatch.setattr(audit, "execute_buy", buy)
    monkeypatch.setattr(audit, "tokens_position_add", AsyncMock())
    return marks, buy


@pytest.mark.asyncio
async def test_the_strategy_watches_instead_of_buying(monkeypatch, watch_only):
    monkeypatch.setattr(trending, "NETWORKS", {"Base": {"chain_id": 8453}})
    monkeypatch.setattr(trending, "tokens_get_by_status", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        trending,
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
        trending,
        "get_security_audit",
        AsyncMock(return_value=("clear", True, {"sell_tax": 0})),
    )
    monkeypatch.setattr(trending, "check_honeypot", AsyncMock(return_value=True))
    monkeypatch.setattr(trending, "simulate_sell", AsyncMock(return_value=True))
    monkeypatch.setattr(
        trending,
        "get_token_metrics",
        AsyncMock(return_value={"liq_eth": 1000.0, "success": True}),
    )
    monkeypatch.setattr(trending, "fetch_eth_usd_price", AsyncMock(return_value=3000.0))
    added = AsyncMock()
    monkeypatch.setattr(trending, "tokens_trending_add", added)
    paper = AsyncMock()
    monkeypatch.setattr(trending, "tokens_position_add", paper)
    buy = AsyncMock()
    monkeypatch.setattr(trending, "execute_buy", buy)

    result = await trending.run_trending_monitor()

    buy.assert_not_awaited()
    added.assert_awaited_once_with(
        PAIR["target_address"], PAIR["pair_address"], "TKN", "watched"
    )
    assert result["buys"] == [] and len(result["watched"]) == 1


@pytest.mark.asyncio
async def test_the_strategy_only_mentions_each_watched_token_once(
    monkeypatch, watch_only
):
    monkeypatch.setattr(trending, "NETWORKS", {"Base": {"chain_id": 8453}})

    async def by_status(status, table):
        if (status, table) == ("watched", "tokens"):
            return [{"target_address": PAIR["target_address"].upper()}]
        return []

    monkeypatch.setattr(trending, "tokens_get_by_status", by_status)
    monkeypatch.setattr(
        trending,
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
    monkeypatch.setattr(trending, "get_security_audit", audit_call)

    result = await trending.run_trending_monitor()

    audit_call.assert_not_awaited()
    assert result.get("watched", []) == []
    assert "Nothing to buy" in result["text"]


@pytest.mark.asyncio
async def test_with_trading_on_watched_tokens_can_be_bought(monkeypatch):
    calls = []

    async def by_status(status, table):
        calls.append((status, table))
        return []

    monkeypatch.setattr(trending, "NETWORKS", {"Base": {"chain_id": 8453}})
    monkeypatch.setattr(trending, "tokens_get_by_status", by_status)
    monkeypatch.setattr(
        trending, "fetch_candidates", AsyncMock(return_value=([], None))
    )

    await trending.run_trending_monitor()

    assert ("watched", "tokens") not in calls


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["execute_buy", "execute_sell"])
async def test_test_mode_refuses_every_trade(monkeypatch, name):
    OPTIONS.update(new_mode=2, trending_mode=2)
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
    "trending,refused",
    [(0, True), (1, False), (2, False)],
)
async def test_selling_runs_unless_the_monitor_is_off(monkeypatch, trending, refused):
    OPTIONS.update(trending_mode=trending)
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
@pytest.mark.parametrize(
    "monitor,error", [("new", None), ("trending", "Watch mode: no buys")]
)
async def test_each_monitor_buys_only_in_its_own_live_mode(monkeypatch, monitor, error):
    OPTIONS.update(new_mode=2, trending_mode=1)
    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    opened = AsyncMock(side_effect=RuntimeError("reached the chain"))
    monkeypatch.setattr(trade, "open_w3", opened)

    if error is None:
        with pytest.raises(RuntimeError, match="reached the chain"):
            await trade.execute_buy(
                {"chain_id": 8453}, PAIR["target_address"], 1, monitor=monitor
            )
    else:
        assert await trade.execute_buy(
            {"chain_id": 8453}, PAIR["target_address"], 1, monitor=monitor
        ) == (None, error)
        opened.assert_not_awaited()


def test_an_unchecked_sale_is_always_retried():
    from crypto_scanner.constants import PAIR_RETRY_ALWAYS

    assert "sell-unchecked" in PAIR_RETRY_ALWAYS
