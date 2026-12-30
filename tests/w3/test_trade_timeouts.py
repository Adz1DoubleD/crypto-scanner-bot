import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ServerDisconnectedError
from web3.exceptions import ContractLogicError, TimeExhausted, Web3RPCError

import crypto_scanner.w3.trade as trade

CONF = {
    "chain_id": 8453,
    "weth": "0x4200000000000000000000000000000000000006",
    "router": "0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24",
}
TOKEN = "0x1111111111111111111111111111111111111111"


def fake_w3():
    w3 = MagicMock()
    w3.eth.account.from_key.return_value = SimpleNamespace(
        address="0x2222222222222222222222222222222222222222"
    )
    w3.eth.account.sign_transaction.return_value = SimpleNamespace(raw_transaction=b"")
    w3.to_wei.return_value = 10**15
    gas = asyncio.get_running_loop().create_future()
    gas.set_result(1)
    w3.eth.gas_price = gas
    w3.eth.get_transaction_count = AsyncMock(return_value=5)
    w3.eth.send_raw_transaction = AsyncMock(return_value=bytes.fromhex("ab" * 32))
    w3.eth.wait_for_transaction_receipt = AsyncMock(
        side_effect=TimeExhausted("not mined in time")
    )
    fn = w3.eth.contract.return_value.functions
    fn.getAmountsOut.return_value.call = AsyncMock(return_value=[10**15, 10**18])
    fn.balanceOf.return_value.call = AsyncMock(return_value=10**18)
    fn.allowance.return_value.call = AsyncMock(return_value=10**30)
    swap = SimpleNamespace(
        estimate_gas=AsyncMock(return_value=100_000),
        build_transaction=AsyncMock(return_value={"to": "0x", "data": "0x"}),
    )
    fn.swapExactETHForTokensSupportingFeeOnTransferTokens.return_value = swap
    fn.swapExactTokensForETHSupportingFeeOnTransferTokens.return_value = swap
    return w3


@pytest.fixture
def chain(monkeypatch):
    reported = MagicMock()
    monkeypatch.setattr(trade.SETTINGS, "private_key", "0x" + "11" * 32)
    monkeypatch.setattr(trade, "OPTIONS", {"slippage": 5, "trading_enabled": 1})
    monkeypatch.setattr(trade, "pool_kind", AsyncMock(return_value=(None, None, None)))
    monkeypatch.setattr(trade.sentry_sdk, "capture_exception", reported)
    monkeypatch.setattr(trade, "nonce_manager", trade.NonceManager())
    return reported


@pytest.mark.asyncio
async def test_buy_that_times_out_after_sending_is_kept_as_pending(chain, monkeypatch):
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=fake_w3()))

    tx_hash, status = await trade.execute_buy(CONF, TOKEN, 0.001)

    assert tx_hash == "ab" * 32
    assert status == "PENDING"
    assert isinstance(chain.call_args.args[0], TimeExhausted)


@pytest.mark.asyncio
async def test_sell_that_times_out_after_sending_is_pending_not_failed(
    chain, monkeypatch
):
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=fake_w3()))
    pos = {"target_address": TOKEN, "pair_address": None}

    assert await trade.execute_sell(CONF, pos) == (None, "PENDING")
    assert isinstance(chain.call_args.args[0], TimeExhausted)


@pytest.mark.asyncio
async def test_a_buy_allows_for_the_tokens_buy_tax_on_top_of_slippage(
    chain, monkeypatch
):
    from crypto_scanner.settings import OPTIONS

    OPTIONS["mode"] = 2
    w3 = fake_w3()
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))

    await trade.execute_buy(CONF, TOKEN, 0.001, buy_tax=0.08)

    buy = w3.eth.contract.return_value.functions
    min_out = buy.swapExactETHForTokensSupportingFeeOnTransferTokens.call_args.args[0]
    assert min_out == int(10**18 * (1 - 0.13))


@pytest.mark.asyncio
async def test_a_sell_allows_for_the_tokens_sell_tax_on_top_of_slippage(
    chain, monkeypatch
):
    w3 = fake_w3()
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))
    pos = {"target_address": TOKEN, "pair_address": None, "sell_tax": 0.10}

    await trade.execute_sell(CONF, pos)

    sell = w3.eth.contract.return_value.functions
    min_eth = sell.swapExactTokensForETHSupportingFeeOnTransferTokens.call_args.args[1]
    assert min_eth == int(10**18 * (1 - 0.15))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome, expected, sentry",
    [
        (None, True, False),
        (ContractLogicError("execution reverted"), False, False),
        (Web3RPCError("execution reverted: STF"), False, False),
        (TimeoutError(), None, False),
        (ServerDisconnectedError(), None, False),
        (TypeError("our bug"), None, True),
    ],
    ids=["sells", "reverts", "node-says-reverted", "timeout", "rpc-down", "our-bug"],
)
async def test_the_sale_check_reports_only_our_own_bugs(
    chain, monkeypatch, outcome, expected, sentry
):
    monkeypatch.setattr(trade.SETTINGS, "wallet_address", "0x" + "12" * 20)
    monkeypatch.setattr(trade, "fake_holding", AsyncMock(return_value={}))
    w3 = fake_w3()
    fn = w3.eth.contract.return_value.functions
    fn.decimals.return_value.call = AsyncMock(return_value=18)
    swap = MagicMock()
    swap.call = AsyncMock(side_effect=outcome, return_value=[])
    fn.swapExactTokensForETHSupportingFeeOnTransferTokens.return_value = swap
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))

    assert await trade.simulate_sell(CONF, TOKEN) is expected
    assert chain.called is sentry


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [(ConnectionError("All RPC endpoints failed"), False), (KeyError("weth"), True)],
    ids=["rpc-down", "our-bug"],
)
async def test_a_sale_check_that_cant_start_is_unknown(
    chain, monkeypatch, caplog, error, sentry
):
    monkeypatch.setattr(trade.SETTINGS, "wallet_address", "0x" + "12" * 20)
    monkeypatch.setattr(trade, "open_w3", AsyncMock(side_effect=error))

    assert await trade.simulate_sell(CONF, TOKEN) is None
    assert chain.called is sentry
    assert ("[RPC]" in caplog.text) is not sentry


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [
        (ServerDisconnectedError(), False),
        (Web3RPCError("nonce too low"), True),
        (TypeError("our bug"), True),
    ],
    ids=["rpc-down", "node-refused", "our-bug"],
)
async def test_a_buy_that_fails_reports_all_but_an_rpc_outage(
    chain, monkeypatch, error, sentry
):
    from crypto_scanner.settings import OPTIONS

    OPTIONS["mode"] = 2
    w3 = fake_w3()
    swap = w3.eth.contract.return_value.functions
    swap = swap.swapExactETHForTokensSupportingFeeOnTransferTokens.return_value
    swap.estimate_gas = AsyncMock(side_effect=error)
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))

    tx_hash, why = await trade.execute_buy(CONF, TOKEN, 0.001)

    assert tx_hash is None and why == str(error)
    assert chain.called is sentry


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [
        (ContractLogicError("execution reverted: STF"), False),
        (Web3RPCError("insufficient funds"), False),
        (TypeError("our bug"), True),
    ],
    ids=["reverts", "node-refused", "our-bug"],
)
async def test_a_sale_whose_gas_cant_be_estimated_reports_only_bugs(
    chain, monkeypatch, error, sentry
):
    w3 = fake_w3()
    swap = w3.eth.contract.return_value.functions
    swap = swap.swapExactTokensForETHSupportingFeeOnTransferTokens.return_value
    swap.estimate_gas = AsyncMock(side_effect=error)
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))
    pos = {"target_address": TOKEN, "pair_address": None}

    tx_hash, _ = await trade.execute_sell(CONF, pos)

    assert tx_hash is None
    assert chain.called is sentry


@pytest.mark.asyncio
async def test_a_buy_needing_more_gas_than_the_limit_is_not_sent(chain, monkeypatch):
    from crypto_scanner.settings import OPTIONS

    OPTIONS["mode"] = 2
    w3 = fake_w3()
    swap = w3.eth.contract.return_value.functions
    swap.swapExactETHForTokensSupportingFeeOnTransferTokens.return_value.estimate_gas = AsyncMock(
        return_value=490_000
    )
    monkeypatch.setattr(trade, "open_w3", AsyncMock(return_value=w3))

    tx_hash, status = await trade.execute_buy(
        {**CONF, "gas_limit_token": 300_000}, TOKEN, 0.001
    )

    assert (tx_hash, status) == (None, "GAS_TOO_HIGH (490,000 gas)")
    w3.eth.send_raw_transaction.assert_not_awaited()


def test_base_allows_enough_gas_for_slipstream_and_v4_swaps():
    from crypto_scanner.networks import NETWORKS

    assert NETWORKS["Base"]["gas_limit_token"] >= 600_000
    assert NETWORKS["Base"]["gas_limit_v4"] >= 600_000
