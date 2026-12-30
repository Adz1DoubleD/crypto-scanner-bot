"""Buying, selling, sale quotes and sell simulations."""

import asyncio
import logging
import time
from typing import Any, cast

import sentry_sdk
from eth_abi import encode
from eth_utils import keccak, to_hex
from web3 import AsyncWeb3, Web3
from web3.exceptions import (
    BadFunctionCallOutput,
    ContractLogicError,
    TimeExhausted,
    Web3RPCError,
)
from web3.types import TxParams

from ..networks import (
    AERO_ROUTER_ABI,
    ERC20_ABI,
    MAX_UINT256,
    ROUTER_ABI,
    V3_QUOTER_ABI,
    V3_ROUTER_ABI,
    V3_ROUTER_SELF,
)
from ..settings import MODE_LIVE, MODE_OFF, OPTIONS, SETTINGS, current_mode
from . import RPC_ERRORS, open_w3, pool_kind
from .slipstream import slip_quote, slip_swap

logger = logging.getLogger(__name__)
DUST_GAS_UNITS = 300_000
WATCH_ONLY = "Watch mode: no buys"
OFF = "Off: no trades are sent"
NO_KEY = "No private key is set"
RECEIPT_TIMEOUT = 60
OZ_ERC20_STORAGE = 0x52C63247E1F47DB19D5CE0460030C497F067CA4CEBF71BA98EEADABE20BACE00


class NonceManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._next: dict[tuple[int, str], int] = {}

    async def reserve(self, w3: AsyncWeb3, address: str, chain_id: int) -> int:
        async with self._lock:
            key = (chain_id, address)
            latest = await w3.eth.get_transaction_count(
                Web3.to_checksum_address(address), "pending"
            )
            nonce = max(latest, self._next.get(key, 0))
            self._next[key] = nonce + 1
            return nonce

    async def reset(self, address: str) -> None:
        async with self._lock:
            for key in [k for k in self._next if k[1] == address]:
                del self._next[key]


nonce_manager = NonceManager()


async def execute_buy(
    conf: dict[str, Any],
    token_addr: str,
    amount_eth: float,
    pair_addr: str | None = None,
    buy_tax: float | None = None,
) -> tuple[str | None, str | None]:
    """Buy the token with ETH. The least accepted is the quote less slippage and
    the token's buy tax (a fraction, 0.05 for 5%)."""
    if current_mode() == MODE_OFF:
        return None, OFF
    if current_mode() != MODE_LIVE or not SETTINGS.private_key:
        return None, WATCH_ONLY
    private_key = SETTINGS.private_key
    buffer = float(OPTIONS.get("slippage", 5.0)) + float(buy_tax or 0) * 100
    w3 = await open_w3(conf)

    account = w3.eth.account.from_key(private_key)
    weth = Web3.to_checksum_address(conf["weth"])
    token = Web3.to_checksum_address(token_addr)
    amount_wei = Web3.to_wei(amount_eth, "ether")

    try:
        stable, fee, slip = await pool_kind(w3, conf, pair_addr)
        if slip:
            out = await slip_quote(w3, slip, weth, token, amount_wei)
            min_output = int(out * (1 - (buffer / 100)))
            swap = slip_swap(
                w3,
                slip,
                weth,
                token,
                account.address,
                amount_wei,
                min_output,
                int(time.time()) + 120,
            )
        elif stable is not None:
            router = w3.eth.contract(
                address=Web3.to_checksum_address(conf["aero_router"]),
                abi=AERO_ROUTER_ABI,
            )
            routes = [_aero_route(conf, weth, token, stable)]
            amounts_out = await router.functions.getAmountsOut(
                amount_wei, routes
            ).call()
            min_output = int(amounts_out[-1] * (1 - (buffer / 100)))
            swap = router.functions.swapExactETHForTokensSupportingFeeOnTransferTokens(
                min_output, routes, account.address, int(time.time()) + 120
            )
        elif fee is None:
            router = w3.eth.contract(
                address=Web3.to_checksum_address(conf["router"]), abi=ROUTER_ABI
            )
            path = [weth, token]
            amounts_out = await router.functions.getAmountsOut(amount_wei, path).call()
            min_output = int(amounts_out[-1] * (1 - (buffer / 100)))
            swap = router.functions.swapExactETHForTokensSupportingFeeOnTransferTokens(
                min_output, path, account.address, int(time.time()) + 120
            )
        else:
            quoter = w3.eth.contract(
                address=Web3.to_checksum_address(conf["v3_quoter"]), abi=V3_QUOTER_ABI
            )
            quote = await quoter.functions.quoteExactInputSingle(
                (weth, token, amount_wei, fee, 0)
            ).call()
            min_output = int(quote[0] * (1 - (buffer / 100)))
            router = w3.eth.contract(
                address=Web3.to_checksum_address(conf["v3_router"]), abi=V3_ROUTER_ABI
            )
            swap = router.functions.exactInputSingle(
                (weth, token, fee, account.address, amount_wei, min_output, 0)
            )

        gas_price = await w3.eth.gas_price
        gas_mult = conf.get("gas_multiplier", 1.25)
        gas_limit_token = conf.get("gas_limit_token", 300000)

        base_tx = {
            "from": account.address,
            "value": amount_wei,
            "nonce": await nonce_manager.reserve(w3, account.address, conf["chain_id"]),
            "gasPrice": gas_price,
            "chainId": conf["chain_id"],
        }

        estimated_gas = await swap.estimate_gas(cast(TxParams, base_tx))
        if estimated_gas * gas_mult > gas_limit_token:
            await nonce_manager.reset(account.address)
            return None, f"GAS_TOO_HIGH ({estimated_gas:,} gas)"
        tx = await swap.build_transaction(
            cast(
                TxParams,
                {
                    **base_tx,
                    "gas": min(int(estimated_gas * gas_mult), gas_limit_token),
                },
            )
        )

        signed = w3.eth.account.sign_transaction(tx, private_key)
        tx_hash = await w3.eth.send_raw_transaction(signed.raw_transaction)

        try:
            receipt = await w3.eth.wait_for_transaction_receipt(
                tx_hash, timeout=RECEIPT_TIMEOUT
            )
        except TimeExhausted as e:
            sentry_sdk.capture_exception(e)
            return tx_hash.hex(), "PENDING"
        if receipt["status"] != 1:
            return None, "BUY_REVERTED"
        return tx_hash.hex(), None

    except Exception as e:
        await nonce_manager.reset(account.address)
        if isinstance(e, RPC_ERRORS) and not isinstance(e, Web3RPCError):
            logger.warning("[RPC] buy of %s failed (%s)", token_addr, type(e).__name__)
        else:
            sentry_sdk.capture_exception(e)
        return None, str(e)


async def execute_sell(
    conf: dict[str, Any],
    pos: dict[str, Any],
    skip_dust: bool = False,
    half: bool = False,
    quote: bool = False,
    amount: int | None = None,
) -> tuple[Any, str | None]:
    if not quote and current_mode() == MODE_OFF:
        return None, OFF
    if not quote and not SETTINGS.private_key:
        return None, NO_KEY
    if pos.get("pool_key") and not quote:
        from .v4trade import execute_v4_sell

        return await execute_v4_sell(conf, pos, half=half)
    private_key = SETTINGS.private_key

    total_slippage = float(pos.get("sell_tax") or 0) * 100 + float(
        OPTIONS.get("slippage", 5.0)
    )

    w3 = await open_w3(conf)

    account = None if quote else w3.eth.account.from_key(private_key)
    token_addr = Web3.to_checksum_address(pos["target_address"])
    weth_addr = Web3.to_checksum_address(conf["weth"])
    token_contract = w3.eth.contract(address=token_addr, abi=ERC20_ABI)

    balance = amount
    if balance is None:
        holder = account.address if account else SETTINGS.wallet_address
        balance = await token_contract.functions.balanceOf(
            Web3.to_checksum_address(holder)
        ).call()
    if balance == 0:
        return None, "No token balance"
    if half:
        balance //= 2

    try:
        gas_mult = conf.get("gas_multiplier", 1.25)
        gas_limit_token = conf.get("gas_limit_token", 300000)
        deadline = int(time.time()) + 120

        if pos.get("pool_key"):
            from .v4trade import quote as v4_quote

            return (
                await v4_quote(w3, conf, pos["pool_key"], token_addr, balance, False),
                None,
            )

        pair_addr = pos.get("pair_address")
        stable, fee, slip = await pool_kind(w3, conf, pair_addr)
        if slip:
            router_addr = Web3.to_checksum_address(slip["router"])
            eth_out = await slip_quote(w3, slip, token_addr, weth_addr, balance)
        elif stable is not None:
            router_addr = Web3.to_checksum_address(conf["aero_router"])
            router = w3.eth.contract(address=router_addr, abi=AERO_ROUTER_ABI)
            routes = [_aero_route(conf, token_addr, weth_addr, stable)]
            eth_out = (await router.functions.getAmountsOut(balance, routes).call())[-1]
        elif fee is None:
            router_addr = Web3.to_checksum_address(conf["router"])
            router = w3.eth.contract(address=router_addr, abi=ROUTER_ABI)
            path = [token_addr, weth_addr]
            eth_out = (await router.functions.getAmountsOut(balance, path).call())[-1]
        else:
            router_addr = Web3.to_checksum_address(conf["v3_router"])
            router = w3.eth.contract(address=router_addr, abi=V3_ROUTER_ABI)
            quoter = w3.eth.contract(
                address=Web3.to_checksum_address(conf["v3_quoter"]), abi=V3_QUOTER_ABI
            )
            eth_out = (
                await quoter.functions.quoteExactInputSingle(
                    (token_addr, weth_addr, balance, fee, 0)
                ).call()
            )[0]

        if quote:
            return eth_out, None
        gas_price = await w3.eth.gas_price
        if skip_dust and eth_out < gas_price * DUST_GAS_UNITS:
            return None, "dust"
        min_eth = int(eth_out * (1 - (total_slippage / 100)))

        if slip:
            swap = slip_swap(
                w3,
                slip,
                token_addr,
                weth_addr,
                account.address,
                balance,
                min_eth,
                deadline,
                unwrap=True,
            )
        elif stable is not None:
            swap = router.functions.swapExactTokensForETHSupportingFeeOnTransferTokens(
                balance, min_eth, routes, account.address, deadline
            )
        elif fee is None:
            swap = router.functions.swapExactTokensForETHSupportingFeeOnTransferTokens(
                balance, min_eth, path, account.address, deadline
            )
        else:
            swap = router.functions.multicall(
                deadline,
                [
                    router.encode_abi(
                        "exactInputSingle",
                        args=[
                            (
                                token_addr,
                                weth_addr,
                                fee,
                                V3_ROUTER_SELF,
                                balance,
                                min_eth,
                                0,
                            )
                        ],
                    ),
                    router.encode_abi("unwrapWETH9", args=[min_eth, account.address]),
                ],
            )

        allowance = await token_contract.functions.allowance(
            account.address, router_addr
        ).call()
        approved_now = False
        if allowance < balance:
            approve_base = {
                "from": account.address,
                "nonce": await nonce_manager.reserve(
                    w3, account.address, conf["chain_id"]
                ),
                "gasPrice": gas_price,
            }
            est_app_gas = await token_contract.functions.approve(
                router_addr, MAX_UINT256
            ).estimate_gas(cast(TxParams, approve_base))

            approve_tx = await token_contract.functions.approve(
                router_addr, MAX_UINT256
            ).build_transaction(
                cast(
                    TxParams,
                    {
                        **approve_base,
                        "gas": min(int(est_app_gas * gas_mult), gas_limit_token),
                    },
                )
            )

            signed_app = w3.eth.account.sign_transaction(approve_tx, private_key)
            app_hash = await w3.eth.send_raw_transaction(signed_app.raw_transaction)
            app_receipt = await w3.eth.wait_for_transaction_receipt(
                app_hash, timeout=30
            )
            if app_receipt["status"] != 1:
                return None, "Approve failed"
            approved_now = True

        sell_base = {
            "from": account.address,
            "nonce": await nonce_manager.reserve(w3, account.address, conf["chain_id"]),
            "gasPrice": gas_price,
            "chainId": conf["chain_id"],
        }

        for attempt in range(3):
            try:
                estimated_sell_gas = await swap.estimate_gas(cast(TxParams, sell_base))
                break
            except Exception as est_e:
                if (
                    approved_now
                    and any(
                        msg in str(est_e) for msg in ("TRANSFER_FROM_FAILED", "STF")
                    )
                    and attempt < 2
                ):
                    await asyncio.sleep(2)
                    continue
                if not isinstance(est_e, (*RPC_ERRORS, ContractLogicError)):
                    sentry_sdk.capture_exception(est_e)
                await nonce_manager.reset(account.address)
                return None, est_e.args[0] if est_e.args else str(est_e)

        tx = await swap.build_transaction(
            cast(
                TxParams,
                {
                    **sell_base,
                    "gas": min(int(estimated_sell_gas * gas_mult), gas_limit_token),
                },
            )
        )

        signed_sell = w3.eth.account.sign_transaction(tx, private_key)
        tx_hash = await w3.eth.send_raw_transaction(signed_sell.raw_transaction)

        try:
            receipt = await w3.eth.wait_for_transaction_receipt(
                tx_hash, timeout=RECEIPT_TIMEOUT
            )
        except TimeExhausted as e:
            sentry_sdk.capture_exception(e)
            return None, "PENDING"

        if receipt["status"] == 1:
            return tx_hash.hex(), None

        try:
            await w3.eth.call(
                cast(
                    TxParams,
                    {
                        "from": tx["from"],
                        "to": tx["to"],
                        "data": tx["data"],
                        "value": tx.get("value", 0),
                    },
                ),
                receipt["blockNumber"],
            )
        except Exception as call_e:
            if not isinstance(call_e, (*RPC_ERRORS, ContractLogicError)):
                sentry_sdk.capture_exception(call_e)
            return None, str(call_e)

        return None, "SELL_REVERTED"

    except Exception as e:
        if account:
            await nonce_manager.reset(account.address)
        if isinstance(e, RPC_ERRORS) and not isinstance(e, Web3RPCError):
            logger.warning("[RPC] sale of %s failed (%s)", token_addr, type(e).__name__)
        else:
            sentry_sdk.capture_exception(e)
        return None, str(e)


async def simulate_sell(
    conf: dict[str, Any], token_addr: str, pair_addr: str | None = None
) -> bool | None:
    try:
        w3 = await open_w3(conf)
        weth_addr = Web3.to_checksum_address(conf["weth"])
        token_addr = Web3.to_checksum_address(token_addr)
        wallet = Web3.to_checksum_address(SETTINGS.wallet_address)

        stable, fee, slip = await pool_kind(w3, conf, pair_addr)
        if slip:
            router_addr = Web3.to_checksum_address(slip["router"])
        elif stable is not None:
            router_addr = Web3.to_checksum_address(conf["aero_router"])
        else:
            router_addr = Web3.to_checksum_address(
                conf["router"] if fee is None else conf["v3_router"]
            )

        token = w3.eth.contract(address=token_addr, abi=ERC20_ABI)
        amount_in = 10 ** await token.functions.decimals().call()
        state_override = await fake_holding(w3, token_addr, wallet, router_addr)
        if state_override is None:
            return None

        if slip:
            swap = slip_swap(
                w3, slip, token_addr, weth_addr, wallet, amount_in, 0, 2**256 - 1
            )
        elif stable is not None:
            router = w3.eth.contract(address=router_addr, abi=AERO_ROUTER_ABI)
            swap = router.functions.swapExactTokensForETHSupportingFeeOnTransferTokens(
                amount_in,
                0,
                [_aero_route(conf, token_addr, weth_addr, stable)],
                wallet,
                2**256 - 1,
            )
        elif fee is None:
            router = w3.eth.contract(address=router_addr, abi=ROUTER_ABI)
            swap = router.functions.swapExactTokensForETHSupportingFeeOnTransferTokens(
                amount_in, 0, [token_addr, weth_addr], wallet, 2**256 - 1
            )
        else:
            router = w3.eth.contract(address=router_addr, abi=V3_ROUTER_ABI)
            swap = router.functions.exactInputSingle(
                (token_addr, weth_addr, fee, wallet, amount_in, 0, 0)
            )

        try:
            await swap.call({"from": wallet}, "latest", state_override=state_override)
            return True
        except ContractLogicError:
            return False
        except Exception as e:
            err = str(e).lower()
            if "revert" in err or "execution reverted" in err:
                return False
            if isinstance(e, RPC_ERRORS):
                logger.warning(
                    "[RPC] sale check of %s failed (%s)", token_addr, type(e).__name__
                )
            else:
                sentry_sdk.capture_exception(e)
            return None

    except (*RPC_ERRORS, BadFunctionCallOutput, ContractLogicError) as e:
        logger.warning(
            "[RPC] sale check of %s failed (%s)", token_addr, type(e).__name__
        )
        return None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return None


async def fake_holding(
    w3: AsyncWeb3, token_addr: str, wallet: str, spender: str
) -> Any:
    """A simulation-only state change that gives the wallet a large balance of
    the token and lets the spender move all of it, or None when the token
    doesn't keep its balances where a standard or OpenZeppelin upgradeable
    token does. Nothing is sent."""
    token = w3.eth.contract(address=Web3.to_checksum_address(token_addr), abi=ERC20_ABI)
    big = 10**36
    big_hex = to_hex(big.to_bytes(32, "big"))
    slots = [*range(30), OZ_ERC20_STORAGE, OZ_ERC20_STORAGE + 1]
    found = {}
    for name, read, place in (
        (
            "balance",
            lambda ov: token.functions.balanceOf(wallet).call(state_override=ov),
            lambda slot: keccak(encode(["address", "uint256"], [wallet, slot])),
        ),
        (
            "allowance",
            lambda ov: token.functions.allowance(wallet, spender).call(
                state_override=ov
            ),
            lambda slot: keccak(
                encode(["address"], [spender])
                + keccak(encode(["address", "uint256"], [wallet, slot]))
            ),
        ),
    ):
        for slot in slots:
            key = to_hex(place(slot))
            try:
                if await read({token_addr: {"stateDiff": {key: big_hex}}}) == big:
                    found[name] = key
                    break
            except (*RPC_ERRORS, BadFunctionCallOutput, ContractLogicError):
                continue
            except Exception as e:
                sentry_sdk.capture_exception(e)
                continue
        else:
            return None
    return {token_addr: {"stateDiff": {key: big_hex for key in found.values()}}}


def _aero_route(
    conf: dict[str, Any], token_in: str, token_out: str, stable: bool
) -> tuple[str, str, bool, str]:
    return (
        token_in,
        token_out,
        stable,
        Web3.to_checksum_address(conf["aero_factory"]),
    )
