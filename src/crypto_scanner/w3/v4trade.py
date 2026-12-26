"""Buying and selling on Uniswap v4 through Uniswap's Universal Router, and a
simulated round trip before a real buy.

A v4 pool is named by its key: both currencies, the fee, the tick spacing and
the hook, saved as "currency0,currency1,fee,spacing,hook". One side is ETH,
either native (the zero address) or WETH. Each trade is a list of steps for the
router's v4 swap, with ETH wrapped first or WETH unwrapped last when the pool
is paired with WETH."""

import logging
import time
from datetime import datetime
from typing import Any, cast

import sentry_sdk
from eth_abi import encode
from web3 import AsyncWeb3, Web3
from web3.exceptions import ContractLogicError, TimeExhausted, Web3RPCError
from web3.types import TxParams

from ..networks import (
    ERC20_ABI,
    MAX_UINT256,
    NATIVE_ETH,
    PERMIT2_ABI,
    V4_ACTIONS,
    V4_CALLER,
    V4_COMMANDS,
    V4_INITIALIZE_TOPIC,
    V4_QUOTER_ABI,
    V4_ROUTER_ABI,
    V4_ROUTER_ITSELF,
)
from ..settings import MODE_LIVE, MODE_OFF, OPTIONS, SETTINGS, current_mode
from . import POOL_CACHE_SIZE, RPC_ERRORS, open_w3
from .trade import NO_KEY, OFF, RECEIPT_TIMEOUT, WATCH_ONLY, nonce_manager

logger = logging.getLogger(__name__)

POOL_KEY = "(address,address,uint24,int24,address)"
STEP_TYPES = {
    "SWAP_EXACT_IN_SINGLE": [f"({POOL_KEY},bool,uint128,uint128,bytes)"],
    "SETTLE": ["address", "uint256", "bool"],
    "SETTLE_ALL": ["address", "uint256"],
    "TAKE": ["address", "address", "uint256"],
    "TAKE_ALL": ["address", "uint256"],
}
OPEN_DELTA = 0
CONTRACT_BALANCE = 1 << 255
MAX_UINT160 = 2**160 - 1
MAX_UINT48 = 2**48 - 1
MOST_LOST_ON_A_ROUND_TRIP = 0.2
LOG_SEARCH = 20
LOG_STEP = 10
POOL_KEYS: dict[str, str] = {}
POOL_KEY_MISSES: dict[str, float] = {}
POOL_KEY_RETRY = 6 * 3600

Route = tuple[bytes, list[bytes], int]


def pool(pool_key: str, token: str) -> tuple[tuple[Any, ...], str, bool]:
    """The pool key as Uniswap takes it, its ETH side, and whether the token is
    currency0."""
    c0, c1, fee, spacing, hook = pool_key.split(",")
    key = (
        Web3.to_checksum_address(c0),
        Web3.to_checksum_address(c1),
        int(fee),
        int(spacing),
        Web3.to_checksum_address(hook),
    )
    token_first = key[0] == Web3.to_checksum_address(token)
    return key, key[1] if token_first else key[0], token_first


def instructions(
    steps: list[tuple[str, list[Any]]], wrap: int = 0, unwrap_min: int | None = None
) -> tuple[bytes, list[bytes]]:
    """The router's commands and their inputs: wrap ETH into WETH first when
    wrap is set, run the v4 steps, then unwrap WETH to the caller when
    unwrap_min is set."""
    commands, inputs = [], []
    if wrap:
        commands.append(V4_COMMANDS["WRAP_ETH"])
        inputs.append(encode(["address", "uint256"], [V4_ROUTER_ITSELF, wrap]))
    commands.append(V4_COMMANDS["V4_SWAP"])
    inputs.append(
        encode(
            ["bytes", "bytes[]"],
            [
                bytes(V4_ACTIONS[name] for name, _ in steps),
                [encode(STEP_TYPES[name], values) for name, values in steps],
            ],
        )
    )
    if unwrap_min is not None:
        commands.append(V4_COMMANDS["UNWRAP_WETH"])
        inputs.append(encode(["address", "uint256"], [V4_CALLER, unwrap_min]))
    return bytes(commands), inputs


def buy_route(pool_key: str, token: str, amount_in: int, min_out: int) -> Route:
    """Swap amount_in of ETH for at least min_out of the token."""
    key, eth, token_first = pool(pool_key, token)
    native = eth == NATIVE_ETH
    steps: list[tuple[str, list[Any]]] = [
        ("SWAP_EXACT_IN_SINGLE", [(key, not token_first, amount_in, min_out, b"")]),
        ("SETTLE_ALL", [eth, amount_in])
        if native
        else ("SETTLE", [eth, amount_in, False]),
        ("TAKE_ALL", [key[0] if token_first else key[1], min_out]),
    ]
    return *instructions(steps, wrap=0 if native else amount_in), amount_in


def sell_route(pool_key: str, token: str, amount_in: int, min_out: int) -> Route:
    """Swap amount_in of the token for at least min_out of ETH."""
    key, eth, token_first = pool(pool_key, token)
    native = eth == NATIVE_ETH
    steps: list[tuple[str, list[Any]]] = [
        ("SWAP_EXACT_IN_SINGLE", [(key, token_first, amount_in, min_out, b"")]),
        ("SETTLE_ALL", [key[0] if token_first else key[1], amount_in]),
        ("TAKE_ALL", [eth, min_out])
        if native
        else ("TAKE", [eth, V4_ROUTER_ITSELF, OPEN_DELTA]),
    ]
    return *instructions(steps, unwrap_min=None if native else min_out), 0


def round_trip_route(pool_key: str, token: str, amount_in: int, min_back: int) -> Route:
    """Buy with amount_in of ETH, then sell every token straight back, getting at
    least min_back of ETH. The tokens really move: out of the pool to the router,
    then from the router back in, so a token that blocks transfers fails it."""
    key, eth, token_first = pool(pool_key, token)
    token_addr = key[0] if token_first else key[1]
    native = eth == NATIVE_ETH
    steps: list[tuple[str, list[Any]]] = [
        ("SWAP_EXACT_IN_SINGLE", [(key, not token_first, amount_in, 0, b"")]),
        ("SETTLE_ALL", [eth, amount_in])
        if native
        else ("SETTLE", [eth, amount_in, False]),
        ("TAKE", [token_addr, V4_ROUTER_ITSELF, OPEN_DELTA]),
        ("SETTLE", [token_addr, CONTRACT_BALANCE, False]),
        ("SWAP_EXACT_IN_SINGLE", [(key, token_first, OPEN_DELTA, 0, b"")]),
        ("TAKE_ALL", [eth, min_back])
        if native
        else ("TAKE", [eth, V4_ROUTER_ITSELF, OPEN_DELTA]),
    ]
    return (
        *instructions(
            steps,
            wrap=0 if native else amount_in,
            unwrap_min=None if native else min_back,
        ),
        amount_in,
    )


async def pool_key_for(
    conf: dict[str, Any], pool_id: str, created_at: str | None
) -> str | None:
    """A v4 pool's key, read from the PoolManager's Initialize event in the
    blocks around when the pool was created. Kept after the first look; None
    when it isn't there, looked for again after POOL_KEY_RETRY seconds."""
    if pool_id in POOL_KEYS:
        return POOL_KEYS[pool_id]
    missed = POOL_KEY_MISSES.get(pool_id)
    if not created_at or (
        missed is not None and time.monotonic() - missed < POOL_KEY_RETRY
    ):
        return None
    w3 = await open_w3(conf)
    latest = int(await w3.eth.block_number)
    born = datetime.fromisoformat(created_at).timestamp()
    low, around = 0, latest
    while around - low > 1:
        middle = (low + around) // 2
        if (await w3.eth.get_block(middle))["timestamp"] < born:
            low = middle
        else:
            around = middle
    found = None
    for start in range(around - LOG_SEARCH, around + LOG_SEARCH, LOG_STEP):
        logs = await w3.eth.get_logs(
            {
                "fromBlock": max(start, 0),
                "toBlock": min(start + LOG_STEP - 1, latest),
                "address": Web3.to_checksum_address(conf["v4_pool_manager"]),
                "topics": [V4_INITIALIZE_TOPIC, pool_id],
            }
        )
        if logs:
            topics, data = logs[0]["topics"], bytes(logs[0]["data"])
            found = ",".join(
                [
                    "0x" + bytes(topics[2])[-20:].hex(),
                    "0x" + bytes(topics[3])[-20:].hex(),
                    str(int.from_bytes(data[0:32])),
                    str(int.from_bytes(data[32:64], signed=True)),
                    "0x" + data[76:96].hex(),
                ]
            )
            break
    cache = POOL_KEY_MISSES if found is None else POOL_KEYS
    if len(cache) >= POOL_CACHE_SIZE:
        cache.clear()
    if found is None:
        POOL_KEY_MISSES[pool_id] = time.monotonic()
    else:
        POOL_KEY_MISSES.pop(pool_id, None)
        POOL_KEYS[pool_id] = found
    return found


async def quote(
    w3: AsyncWeb3,
    conf: dict[str, Any],
    pool_key: str,
    token: str,
    amount_in: int,
    buying: bool,
) -> int:
    """What a swap of amount_in would return now, from Uniswap's v4 Quoter."""
    key, _, token_first = pool(pool_key, token)
    quoter = w3.eth.contract(
        address=Web3.to_checksum_address(conf["v4_quoter"]), abi=V4_QUOTER_ABI
    )
    out, _ = await quoter.functions.quoteExactInputSingle(
        (key, token_first != buying, amount_in, b"")
    ).call()
    return int(out)


async def send(
    w3: AsyncWeb3, conf: dict[str, Any], call: Any, value: int = 0
) -> tuple[str | None, str | None]:
    """Sign and send one call from the wallet and wait for it. Returns the
    transaction hash, or why not; "PENDING" when it was sent but not yet mined."""
    account = w3.eth.account.from_key(SETTINGS.private_key)
    base = {
        "from": account.address,
        "value": value,
        "nonce": await nonce_manager.reserve(w3, account.address, conf["chain_id"]),
        "gasPrice": await w3.eth.gas_price,
        "chainId": conf["chain_id"],
    }
    try:
        gas = await call.estimate_gas(cast(TxParams, base))
        tx = await call.build_transaction(
            cast(
                TxParams,
                {
                    **base,
                    "gas": min(
                        int(gas * conf.get("gas_multiplier", 1.25)),
                        conf.get("gas_limit_v4", 500_000),
                    ),
                },
            )
        )
        signed = w3.eth.account.sign_transaction(tx, SETTINGS.private_key)
        tx_hash = await w3.eth.send_raw_transaction(signed.raw_transaction)
    except Exception as e:
        if not isinstance(e, (*RPC_ERRORS, ContractLogicError)):
            sentry_sdk.capture_exception(e)
        await nonce_manager.reset(account.address)
        return None, e.args[0] if e.args else str(e)
    try:
        receipt = await w3.eth.wait_for_transaction_receipt(
            tx_hash, timeout=RECEIPT_TIMEOUT
        )
    except TimeExhausted as e:
        sentry_sdk.capture_exception(e)
        return tx_hash.hex(), "PENDING"
    if receipt["status"] != 1:
        return None, "REVERTED"
    return tx_hash.hex(), None


async def execute_v4_buy(
    conf: dict[str, Any],
    pool_key: str,
    token: str,
    amount_eth: float,
    monitor: str = "trending",
    buy_tax: float | None = None,
) -> tuple[str | None, str | None]:
    """Buy the token with ETH in its v4 pool when the monitor is on Live. The
    least accepted is the quote less slippage and the buy tax."""
    if current_mode(monitor) == MODE_OFF:
        return None, OFF
    if current_mode(monitor) != MODE_LIVE or not SETTINGS.private_key:
        return None, WATCH_ONLY
    try:
        w3 = await open_w3(conf)
        amount_in = Web3.to_wei(amount_eth, "ether")
        expected = await quote(w3, conf, pool_key, token, amount_in, buying=True)
        allowed = float(OPTIONS.get("slippage", 5.0)) + float(buy_tax or 0) * 100
        commands, inputs, value = buy_route(
            pool_key, token, amount_in, int(expected * (1 - allowed / 100))
        )
        router = w3.eth.contract(
            address=Web3.to_checksum_address(conf["v4_router"]), abi=V4_ROUTER_ABI
        )
        call = router.functions.execute(commands, inputs, int(time.time()) + 120)
        return await send(w3, conf, call, value)
    except Exception as e:
        if isinstance(e, RPC_ERRORS) and not isinstance(e, Web3RPCError):
            logger.warning("[RPC] v4 buy of %s failed (%s)", token, type(e).__name__)
        else:
            sentry_sdk.capture_exception(e)
        return None, str(e)


async def execute_v4_sell(
    conf: dict[str, Any], pos: dict[str, Any], half: bool = False
) -> tuple[str | None, str | None]:
    """Sell the position's tokens back to ETH in its v4 pool. The first sale of a
    token approves Permit2, and Permit2 the Universal Router, once each."""
    if not SETTINGS.private_key:
        return None, NO_KEY
    try:
        w3 = await open_w3(conf)
        account = w3.eth.account.from_key(SETTINGS.private_key)
        token_addr = Web3.to_checksum_address(pos["target_address"])
        token = w3.eth.contract(address=token_addr, abi=ERC20_ABI)
        amount = await token.functions.balanceOf(account.address).call()
        if amount == 0:
            return None, "No token balance"
        if half:
            amount //= 2
        expected = await quote(w3, conf, pos["pool_key"], token_addr, amount, False)
        allowed = (
            float(OPTIONS.get("slippage", 5.0)) + float(pos.get("sell_tax") or 0) * 100
        )
        permit2 = Web3.to_checksum_address(conf["permit2"])
        router_addr = Web3.to_checksum_address(conf["v4_router"])
        if await token.functions.allowance(account.address, permit2).call() < amount:
            _, error = await send(
                w3, conf, token.functions.approve(permit2, MAX_UINT256)
            )
            if error == "PENDING":
                return None, error
            if error:
                return None, f"Approve failed: {error}"
        permits = w3.eth.contract(address=permit2, abi=PERMIT2_ABI)
        allowed_now, expires, _ = await permits.functions.allowance(
            account.address, token_addr, router_addr
        ).call()
        if allowed_now < amount or expires < time.time() + 300:
            _, error = await send(
                w3,
                conf,
                permits.functions.approve(
                    token_addr, router_addr, MAX_UINT160, MAX_UINT48
                ),
            )
            if error == "PENDING":
                return None, error
            if error:
                return None, f"Permit2 approve failed: {error}"
        commands, inputs, _ = sell_route(
            pos["pool_key"], token_addr, amount, int(expected * (1 - allowed / 100))
        )
        router = w3.eth.contract(address=router_addr, abi=V4_ROUTER_ABI)
        tx_hash, error = await send(
            w3, conf, router.functions.execute(commands, inputs, int(time.time()) + 120)
        )
        return (None, error) if error == "PENDING" else (tx_hash, error)
    except Exception as e:
        if isinstance(e, RPC_ERRORS) and not isinstance(e, Web3RPCError):
            logger.warning(
                "[RPC] v4 sale of %s failed (%s)",
                pos.get("target_address"),
                type(e).__name__,
            )
        else:
            sentry_sdk.capture_exception(e)
        return None, str(e)


async def simulate_v4(
    conf: dict[str, Any], pool_key: str, token: str, amount_eth: float
) -> bool | None:
    """Whether buying amount_eth of the token and selling it straight back would
    go through from the wallet now, losing no more than a fifth on the way. A
    simulation: nothing is sent, and the wallet is given the ETH for it inside
    the simulation, so it works on Watch with an empty wallet. None means it
    couldn't be told."""
    try:
        w3 = await open_w3(conf)
        wallet = Web3.to_checksum_address(SETTINGS.wallet_address)
        amount_in = Web3.to_wei(amount_eth, "ether")
        commands, inputs, value = round_trip_route(
            pool_key,
            token,
            amount_in,
            int(amount_in * (1 - MOST_LOST_ON_A_ROUND_TRIP)),
        )
        router = w3.eth.contract(
            address=Web3.to_checksum_address(conf["v4_router"]), abi=V4_ROUTER_ABI
        )
        await router.functions.execute(commands, inputs, int(time.time()) + 120).call(
            cast(TxParams, {"from": wallet, "value": value}),
            "latest",
            state_override=cast(Any, {wallet: {"balance": hex(value * 2)}}),
        )
        return True
    except ContractLogicError:
        return False
    except RPC_ERRORS as e:
        logger.warning("[RPC] v4 round trip of %s failed (%s)", token, type(e).__name__)
        return None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return None
