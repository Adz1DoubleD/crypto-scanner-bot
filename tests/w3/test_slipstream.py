from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from eth_abi import decode
from web3 import AsyncWeb3, Web3

import crypto_scanner.w3 as w3_core
from conftest import SAMPLE_ADDR
from crypto_scanner.networks import NETWORKS
from crypto_scanner.w3.slipstream import slip_quote, slip_swap

BASE = NETWORKS["Base"]
NEW_FACTORY = "0x9CB220581b91b0C83223012FE69688b92aD07a76"
OLD_FACTORY = "0x5e7BB104d84c7CB9B682AaC2F3d509f5F406809A"
WETH = Web3.to_checksum_address(BASE["weth"])
TOKEN = Web3.to_checksum_address("0x" + "ab" * 20)
WALLET = Web3.to_checksum_address("0x" + "cd" * 20)


def fake_cl_pool(factory, tick_spacing=100):
    factory_call = AsyncMock(return_value=factory)
    functions = SimpleNamespace(
        factory=lambda: SimpleNamespace(call=factory_call),
        tickSpacing=lambda: SimpleNamespace(call=AsyncMock(return_value=tick_spacing)),
    )
    w3 = SimpleNamespace(
        eth=SimpleNamespace(
            contract=lambda address, abi: SimpleNamespace(functions=functions)
        )
    )
    return w3, factory_call


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "factory,by_pool",
    [(NEW_FACTORY, True), (OLD_FACTORY, False)],
    ids=["newest-factory", "original-factory"],
)
async def test_a_slipstream_pool_gets_its_factorys_router_and_quoter(
    monkeypatch, factory, by_pool
):
    monkeypatch.setattr(w3_core, "slip_pools", {})
    w3, factory_call = fake_cl_pool(factory, tick_spacing=200)

    slip = await w3_core._slipstream(w3, BASE, SAMPLE_ADDR)
    again = await w3_core._slipstream(w3, BASE, SAMPLE_ADDR.lower())

    expected = BASE["slipstream"][factory.lower()]
    assert slip == {
        **expected,
        "pool": Web3.to_checksum_address(SAMPLE_ADDR),
        "tick_spacing": 200,
    }
    assert slip["by_pool"] is by_pool
    assert again == slip
    factory_call.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_pool_from_another_factory_is_not_slipstream(monkeypatch):
    monkeypatch.setattr(w3_core, "slip_pools", {})
    w3, _ = fake_cl_pool("0x" + "ee" * 20)

    assert await w3_core._slipstream(w3, BASE, SAMPLE_ADDR) is None


@pytest.mark.asyncio
async def test_pool_kind_skips_the_fee_check_for_slipstream(monkeypatch):
    slip = {"router": "0xr", "tick_spacing": 100}
    fee = AsyncMock(return_value=500)
    monkeypatch.setattr(w3_core, "_aero_stable", AsyncMock(return_value=None))
    monkeypatch.setattr(w3_core, "_slipstream", AsyncMock(return_value=slip))
    monkeypatch.setattr(w3_core, "_pool_fee", fee)

    assert await w3_core.pool_kind(None, BASE, SAMPLE_ADDR) == (None, None, slip)
    fee.assert_not_awaited()


def slip(factory=NEW_FACTORY, tick_spacing=100):
    return {
        **BASE["slipstream"][factory.lower()],
        "pool": Web3.to_checksum_address(SAMPLE_ADDR),
        "tick_spacing": tick_spacing,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "factory,fn,args",
    [
        (NEW_FACTORY, "quoteExactInputSingleV3", (SAMPLE_ADDR, WETH, 10**14, 0)),
        (OLD_FACTORY, "quoteExactInputSingle", ((WETH, TOKEN, 10**14, 100, 0),)),
    ],
    ids=["by-pool", "by-tick-spacing"],
)
async def test_quotes_go_to_the_factorys_own_quoter(factory, fn, args):
    calls = []

    def contract(address, abi):
        def make(name):
            def build(*a):
                calls.append((address, name, a))
                return SimpleNamespace(call=AsyncMock(return_value=(1234, 0, 0)))

            return build

        return SimpleNamespace(
            functions=SimpleNamespace(
                quoteExactInputSingleV3=make("quoteExactInputSingleV3"),
                quoteExactInputSingle=make("quoteExactInputSingle"),
            )
        )

    w3 = SimpleNamespace(eth=SimpleNamespace(contract=contract))
    pool = slip(factory)

    assert await slip_quote(w3, pool, WETH, TOKEN, 10**14) == 1234
    assert calls == [(Web3.to_checksum_address(pool["quoter"]), fn, args)]


def test_a_buy_swaps_straight_into_the_wallet():
    pool = slip(tick_spacing=200)

    swap = slip_swap(AsyncWeb3(), pool, WETH, TOKEN, WALLET, 10**14, 99, 1_000)

    assert swap.fn_name == "exactInputSingle"
    assert swap.address == Web3.to_checksum_address(pool["router"])
    assert swap.args == ((WETH, TOKEN, 200, WALLET, 1_000, 10**14, 99, 0),)


def test_a_sale_unwraps_the_weth_into_eth_for_the_wallet():
    pool = slip(OLD_FACTORY)
    router = Web3.to_checksum_address(pool["router"])

    swap = slip_swap(
        AsyncWeb3(), pool, TOKEN, WETH, WALLET, 500, 77, 1_000, unwrap=True
    )

    assert swap.fn_name == "multicall"
    first, second = (bytes.fromhex(call[2:]) for call in swap.args[0])
    assert first[:4] == bytes.fromhex("a026383e")
    params = decode(
        ["(address,address,int24,address,uint256,uint256,uint256,uint160)"],
        first[4:],
    )[0]
    assert params[3].lower() == router.lower()
    assert params[5:7] == (500, 77)
    assert second[:4] == bytes.fromhex("49404b7c")
    assert decode(["uint256", "address"], second[4:]) == (77, WALLET.lower())
