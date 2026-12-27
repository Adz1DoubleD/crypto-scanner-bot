"""Balances, the ETH price, DEX names and real trade results."""

import asyncio
import logging
import time
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import sentry_sdk
from eth_typing import HexStr
from web3 import Web3

from ..db.options import option_set
from ..networks import CHAINLINK_ABI, CHAINLINK_ETH_USD, NETWORKS, WETH_WITHDRAWAL_TOPIC
from ..settings import OPTIONS, SETTINGS
from . import RPC_ERRORS, open_w3, pool_kind

logger = logging.getLogger(__name__)


async def dex_name(
    conf: dict[str, Any], pair_addr: str | None, short: bool = False
) -> str | None:
    try:
        w3 = await open_w3(conf)
        stable, fee, slip = await pool_kind(w3, conf, pair_addr)
    except RPC_ERRORS as e:
        logger.warning(
            "[RPC] couldn't name the DEX of %s (%s)", pair_addr, type(e).__name__
        )
        return None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return None
    if slip:
        return "Aero CL" if short else "Aerodrome Slipstream"
    if stable is not None:
        kind = "stable" if stable else "volatile"
        return f"Aero {kind}" if short else f"Aerodrome ({kind})"
    if short:
        return "V2" if fee is None else f"V3 {fee / 10_000:g}%"
    return "Uniswap V2" if fee is None else f"Uniswap V3 ({fee / 10_000:g}%)"


async def fetch_network_bal(
    name: str, conf: dict[str, Any], address: str | None
) -> tuple[str, float | None]:
    if not address:
        return name, None
    w3 = await open_w3(conf)
    try:
        eth_val = float(
            Web3.from_wei(
                await w3.eth.get_balance(Web3.to_checksum_address(address)), "ether"
            )
        )
        return name, eth_val
    except RPC_ERRORS as e:
        logger.warning(
            "[RPC] couldn't read the %s balance (%s)", name, type(e).__name__
        )
        return name, None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return name, None


async def fetch_eth_usd_price() -> float:
    try:
        w3 = await open_w3(NETWORKS["Ethereum"])
        contract = w3.eth.contract(
            address=Web3.to_checksum_address(CHAINLINK_ETH_USD),
            abi=CHAINLINK_ABI,
        )
        _, answer, _, _, _ = await contract.functions.latestRoundData().call()
        return float(answer) / 1e8
    except RPC_ERRORS as e:
        logger.warning("[RPC] couldn't read the ETH price (%s)", type(e).__name__)
        return 0.0
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return 0.0


async def eth_balance_delta(current_eth: float) -> float | None:
    try:
        snap = float(OPTIONS.get("eth_bal_snapshot") or 0)
        snap_ts = float(OPTIONS.get("eth_bal_snapshot_ts") or 0)
    except (ValueError, TypeError):
        snap, snap_ts = 0.0, 0.0

    now = time.time()
    day = 24 * 60 * 60

    if snap <= 0 or snap_ts <= 0:
        await option_set("eth_bal_snapshot", round(current_eth, 8))
        await option_set("eth_bal_snapshot_ts", now)
        return None

    pct = (current_eth - snap) / snap * 100

    if now - snap_ts >= day:
        await option_set("eth_bal_snapshot", round(current_eth, 8))
        await option_set("eth_bal_snapshot_ts", now)

    return pct


async def wallet_balances() -> dict[str, Any]:
    """The wallet's ETH on each network, for the website's Balances.

    Returns "networks" as [(name, eth or None when it couldn't be read)], plus
    "total", "eth_usd", "delta", the % change since a snapshot taken once a day
    (None when there isn't one yet or a network couldn't be read), and "since",
    when that snapshot was taken, as "Sat 09:05".
    """
    eth_usd, networks = await asyncio.gather(
        fetch_eth_usd_price(),
        asyncio.gather(
            *(
                fetch_network_bal(n, c, SETTINGS.wallet_address)
                for n, c in NETWORKS.items()
            )
        ),
    )
    total = sum(eth for _, eth in networks if eth is not None)
    taken = float(OPTIONS.get("eth_bal_snapshot_ts") or 0)
    complete = all(eth is not None for _, eth in networks)
    return {
        "networks": list(networks),
        "total": total,
        "eth_usd": eth_usd,
        "delta": await eth_balance_delta(total) if complete else None,
        "since": f"{datetime.fromtimestamp(taken, ZoneInfo(SETTINGS.timezone)):%a %H:%M}"
        if taken
        else "",
    }


async def trade_result(
    conf: dict[str, Any],
    buy_tx: str | None,
    sell_tx: str | None = None,
    earlier_eth: object = None,
) -> dict[str, Any] | None:
    """What a trade really cost and brought back, in ETH, gas included. A sale's
    ETH is the WETH it unwrapped, or for a sale into a native-ETH pool, how much
    the wallet's balance rose in that block. earlier_eth is ETH an earlier half
    sale already brought back."""
    if not buy_tx:
        return None
    try:
        w3 = await open_w3(conf)
        weth = conf["weth"].lower()
        buy_tx = "0x" + buy_tx.removeprefix("0x")

        buy, buy_receipt = await asyncio.gather(
            w3.eth.get_transaction(HexStr(buy_tx)),
            w3.eth.get_transaction_receipt(HexStr(buy_tx)),
        )
        spent = buy["value"] + _tx_fee(buy_receipt)
        received = int(Decimal(str(earlier_eth or 0)) * 10**18)

        if sell_tx:
            sell_receipt = await w3.eth.get_transaction_receipt(
                HexStr("0x" + sell_tx.removeprefix("0x"))
            )
            withdrawals = [
                int.from_bytes(bytes(log["data"]), "big")
                for log in sell_receipt["logs"]
                if log["address"].lower() == weth
                and "0x" + bytes(log["topics"][0]).hex() == WETH_WITHDRAWAL_TOPIC
            ]
            if withdrawals:
                received += withdrawals[-1] - _tx_fee(sell_receipt)
            else:
                wallet, block = sell_receipt["from"], sell_receipt["blockNumber"]
                before, after = await asyncio.gather(
                    w3.eth.get_balance(wallet, block - 1),
                    w3.eth.get_balance(wallet, block),
                )
                received += after - before

        return {
            "eth_spent": spent / 10**18,
            "eth_received": received / 10**18,
            "pnl": round((received - spent) / spent * 100, 2) if spent else None,
        }
    except RPC_ERRORS as e:
        logger.warning("[RPC] couldn't read trade %s (%s)", buy_tx, type(e).__name__)
        return None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return None


def _tx_fee(receipt: Any) -> int:
    l1_fee = receipt.get("l1Fee") or 0
    l1_fee = int(l1_fee, 16) if isinstance(l1_fee, str) else int(l1_fee)
    return receipt["gasUsed"] * receipt["effectiveGasPrice"] + l1_fee
