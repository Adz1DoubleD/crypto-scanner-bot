from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from eth_abi import decode
from web3.exceptions import ContractCustomError

import crypto_scanner.w3.v4trade as v4trade
from crypto_scanner.networks import NATIVE_ETH, V4_ACTIONS, V4_COMMANDS

TOKEN = "0x" + "ab" * 20
WETH = "0x4200000000000000000000000000000000000006"
HOOK = "0x" + "00" * 20
NATIVE_POOL = f"{NATIVE_ETH},{TOKEN},3000,60,{HOOK}"
WETH_POOL = f"{WETH},{TOKEN},3000,60,{HOOK}"
CONF = {"v4_router": "0x6fF5693b99212Da76ad316178A184AB56D299b43"}


def steps(commands, inputs):
    """The v4 step names, in order, from a route's V4_SWAP input."""
    names = {code: name for name, code in V4_ACTIONS.items()}
    swap = inputs[list(commands).index(V4_COMMANDS["V4_SWAP"])]
    actions, params = decode(["bytes", "bytes[]"], swap)
    return [names[a] for a in actions], params


def zero_for_one(params, at=0):
    return decode(list(v4trade.STEP_TYPES["SWAP_EXACT_IN_SINGLE"]), params[at])[0][1]


@pytest.mark.parametrize(
    "pool,commands,settle",
    [
        (NATIVE_POOL, ["V4_SWAP"], "SETTLE_ALL"),
        (WETH_POOL, ["WRAP_ETH", "V4_SWAP"], "SETTLE"),
    ],
    ids=["native-eth", "weth"],
)
def test_a_buy_pays_eth_and_takes_the_token(pool, commands, settle):
    sent, inputs, value = v4trade.buy_route(pool, TOKEN, 10**14, 5)

    assert list(sent) == [V4_COMMANDS[c] for c in commands]
    names, params = steps(sent, inputs)
    assert names == ["SWAP_EXACT_IN_SINGLE", settle, "TAKE_ALL"]
    assert zero_for_one(params) is True
    assert decode(["address", "uint256"], params[2]) == (TOKEN, 5)
    assert value == 10**14


@pytest.mark.parametrize(
    "pool,commands,take",
    [
        (NATIVE_POOL, ["V4_SWAP"], "TAKE_ALL"),
        (WETH_POOL, ["V4_SWAP", "UNWRAP_WETH"], "TAKE"),
    ],
    ids=["native-eth", "weth"],
)
def test_a_sale_pays_the_token_and_takes_eth(pool, commands, take):
    sent, inputs, value = v4trade.sell_route(pool, TOKEN, 1000, 7)

    assert list(sent) == [V4_COMMANDS[c] for c in commands]
    names, params = steps(sent, inputs)
    assert names == ["SWAP_EXACT_IN_SINGLE", "SETTLE_ALL", take]
    assert zero_for_one(params) is False
    assert decode(["address", "uint256"], params[1]) == (TOKEN, 1000)
    assert value == 0
    if take == "TAKE":
        assert decode(["address", "uint256"], inputs[1])[1] == 7


def test_a_round_trip_moves_the_tokens_out_and_back():
    sent, inputs, value = v4trade.round_trip_route(
        NATIVE_POOL, TOKEN, 10**14, 8 * 10**13
    )

    names, params = steps(sent, inputs)
    assert names == [
        "SWAP_EXACT_IN_SINGLE",
        "SETTLE_ALL",
        "TAKE",
        "SETTLE",
        "SWAP_EXACT_IN_SINGLE",
        "TAKE_ALL",
    ]
    assert zero_for_one(params, 0) is True and zero_for_one(params, 4) is False
    _, _, paid_by_user = decode(["address", "uint256", "bool"], params[3])
    assert paid_by_user is False
    assert decode(["address", "uint256"], params[5]) == (NATIVE_ETH, 8 * 10**13)
    assert value == 10**14


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome,expected,sentry",
    [
        (None, True, False),
        (ContractCustomError("0xbe8b8507", "0xbe8b8507"), False, False),
        (TimeoutError(), None, False),
        (TypeError("our bug"), None, True),
    ],
    ids=["goes-through", "rejected", "no-answer", "our-bug"],
)
async def test_the_round_trip_check(monkeypatch, outcome, expected, sentry):
    from crypto_scanner.settings import SETTINGS

    reported = MagicMock()
    monkeypatch.setattr(SETTINGS, "wallet_address", "0x" + "12" * 20)
    monkeypatch.setattr(v4trade.sentry_sdk, "capture_exception", reported)
    call = AsyncMock(side_effect=outcome) if outcome else AsyncMock(return_value=[])
    router = MagicMock()
    router.functions.execute.return_value.call = call
    w3 = MagicMock()
    w3.eth.contract.return_value = router
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))

    assert await v4trade.simulate_v4(CONF, NATIVE_POOL, TOKEN, 0.0001) is expected
    assert reported.called is sentry


@pytest.mark.asyncio
async def test_a_pool_key_is_read_from_its_creation_event(monkeypatch):
    from hexbytes import HexBytes

    v4trade.POOL_KEYS.clear()
    hook = "b429d62f8f3bffb98cdb9569533ea23bf0ba28cc"
    log = {
        "topics": [
            HexBytes("0x" + "dd" * 32),
            HexBytes("0x" + "cd" * 32),
            HexBytes("0x" + "00" * 32),
            HexBytes("0x" + "00" * 12 + "ab" * 20),
        ],
        "data": HexBytes(
            (8388608).to_bytes(32, "big")
            + (200).to_bytes(32, "big", signed=True)
            + bytes(12)
            + bytes.fromhex(hook)
            + bytes(64)
        ),
    }
    w3 = MagicMock()
    w3.eth.block_number = asyncio_value(1_000_000)
    w3.eth.get_block = AsyncMock(
        side_effect=lambda n: {"timestamp": 1_700_000_000 - (1_000_000 - n) * 0.2}
    )
    w3.eth.get_logs = AsyncMock(side_effect=[[], [log]])
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))
    conf = {"v4_pool_manager": "0x498581fF718922c3f8e6A244956aF099B2652b2b"}
    born = "2023-11-14T22:12:20+00:00"

    key = await v4trade.pool_key_for(conf, "0x" + "cd" * 32, born)

    assert key == f"{NATIVE_ETH},0x{'ab' * 20},8388608,200,0x{hook}"
    asked = w3.eth.get_logs.await_args.args[0]
    assert asked["topics"][1] == "0x" + "cd" * 32
    assert asked["toBlock"] - asked["fromBlock"] == v4trade.LOG_STEP - 1
    w3.eth.get_logs.reset_mock()
    assert await v4trade.pool_key_for(conf, "0x" + "cd" * 32, born) == key
    w3.eth.get_logs.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_old_pool_is_found_after_the_blocks_got_faster(monkeypatch):
    v4trade.POOL_KEYS.clear()
    switch, latest = 900_000, 1_000_000

    def stamp(n):
        assert 0 <= n <= latest
        if n <= switch:
            return {"timestamp": 1_600_000_000 + n * 2}
        return {"timestamp": 1_600_000_000 + switch * 2 + (n - switch) * 0.2}

    w3 = MagicMock()
    w3.eth.block_number = asyncio_value(latest)
    w3.eth.get_block = AsyncMock(side_effect=stamp)
    w3.eth.get_logs = AsyncMock(return_value=[])
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))
    conf = {"v4_pool_manager": "0x498581fF718922c3f8e6A244956aF099B2652b2b"}
    born = datetime.fromtimestamp(1_600_000_000 + 300_000 * 2, UTC).isoformat()

    assert await v4trade.pool_key_for(conf, "0x" + "ef" * 32, born) is None

    windows = [call.args[0] for call in w3.eth.get_logs.await_args_list]
    assert windows[0]["fromBlock"] <= 300_000 <= windows[-1]["toBlock"]


def asyncio_value(value):
    import asyncio

    done = asyncio.Future()
    done.set_result(value)
    return done


@pytest.mark.asyncio
async def test_a_pool_key_not_found_is_looked_for_again_later(monkeypatch):
    v4trade.POOL_KEYS.clear()
    v4trade.POOL_KEY_MISSES.clear()
    w3 = MagicMock()
    w3.eth.block_number = asyncio_value(1_000)
    w3.eth.get_block = AsyncMock(return_value={"timestamp": 0})
    w3.eth.get_logs = AsyncMock(return_value=[])
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))
    conf = {"v4_pool_manager": "0x498581fF718922c3f8e6A244956aF099B2652b2b"}
    pool_id, born = "0x" + "ef" * 32, "2023-11-14T22:12:20+00:00"

    assert await v4trade.pool_key_for(conf, pool_id, born) is None
    w3.eth.get_logs.reset_mock()
    assert await v4trade.pool_key_for(conf, pool_id, born) is None
    w3.eth.get_logs.assert_not_awaited()
    v4trade.POOL_KEY_MISSES[pool_id] -= v4trade.POOL_KEY_RETRY + 1
    assert await v4trade.pool_key_for(conf, pool_id, born) is None
    w3.eth.get_logs.assert_awaited()
    assert pool_id not in v4trade.POOL_KEYS


@pytest.mark.asyncio
async def test_a_v4_position_is_sold_through_the_v4_router(monkeypatch):
    import crypto_scanner.w3.trade as trade
    from crypto_scanner.settings import OPTIONS, SETTINGS

    OPTIONS["trending_mode"] = 2
    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    sold = AsyncMock(return_value=("0xsold", None))
    monkeypatch.setattr(v4trade, "execute_v4_sell", sold)
    pos = {"target_address": TOKEN, "pool_key": NATIVE_POOL}

    assert await trade.execute_sell({"chain_id": 8453}, pos, half=True) == (
        "0xsold",
        None,
    )
    sold.assert_awaited_once_with({"chain_id": 8453}, pos, half=True)


@pytest.mark.asyncio
async def test_a_v4_sale_not_confirmed_yet_stays_open(monkeypatch):
    from crypto_scanner.settings import SETTINGS

    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    w3 = MagicMock()
    w3.eth.account.from_key.return_value.address = "0x" + "22" * 20
    fn = w3.eth.contract.return_value.functions
    fn.balanceOf.return_value.call = AsyncMock(return_value=10**18)
    fn.allowance.return_value.call = AsyncMock(side_effect=[2**200, (2**150, 2**40, 0)])
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))
    monkeypatch.setattr(v4trade, "quote", AsyncMock(return_value=10**15))
    monkeypatch.setattr(v4trade, "send", AsyncMock(return_value=("ab" * 32, "PENDING")))
    conf = {**CONF, "permit2": "0x" + "33" * 20}
    pos = {"target_address": TOKEN, "pool_key": NATIVE_POOL}

    assert await v4trade.execute_v4_sell(conf, pos) == (None, "PENDING")


@pytest.mark.asyncio
async def test_a_v4_trade_the_node_refuses_frees_its_nonce(monkeypatch):
    from crypto_scanner.settings import SETTINGS

    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "11" * 32)
    monkeypatch.setattr(
        v4trade,
        "nonce_manager",
        MagicMock(reserve=AsyncMock(return_value=5), reset=AsyncMock()),
    )
    w3 = MagicMock()
    w3.eth.account.from_key.return_value.address = "0x" + "22" * 20
    w3.eth.gas_price = asyncio_value(1)
    w3.eth.send_raw_transaction = AsyncMock(side_effect=ValueError("nonce too low"))
    call = MagicMock(
        estimate_gas=AsyncMock(return_value=100_000),
        build_transaction=AsyncMock(return_value={}),
    )

    assert await v4trade.send(w3, {"chain_id": 8453}, call) == (None, "nonce too low")
    v4trade.nonce_manager.reset.assert_awaited_once()
