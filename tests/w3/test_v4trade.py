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
    "outcome,expected",
    [
        (None, True),
        (ContractCustomError("0xbe8b8507", "0xbe8b8507"), False),
        (TimeoutError(), None),
    ],
    ids=["goes-through", "rejected", "no-answer"],
)
async def test_the_round_trip_check(monkeypatch, outcome, expected):
    from crypto_scanner.settings import SETTINGS

    monkeypatch.setattr(SETTINGS, "wallet_address", "0x" + "12" * 20)
    monkeypatch.setattr(v4trade.sentry_sdk, "capture_exception", lambda e: None)
    call = AsyncMock(side_effect=outcome) if outcome else AsyncMock(return_value=[])
    router = MagicMock()
    router.functions.execute.return_value.call = call
    w3 = MagicMock()
    w3.eth.contract.return_value = router
    monkeypatch.setattr(v4trade, "open_w3", AsyncMock(return_value=w3))

    assert await v4trade.simulate_v4(CONF, NATIVE_POOL, TOKEN, 0.0001) is expected
