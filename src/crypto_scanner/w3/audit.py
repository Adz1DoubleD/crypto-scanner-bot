"""Finding Trending candidates and checking them before a buy: security,
honeypots and pool data."""

import asyncio
import logging
from datetime import datetime
from decimal import Decimal, getcontext
from typing import Any

import httpx
import sentry_sdk
from web3 import Web3
from web3.exceptions import BadFunctionCallOutput, ContractLogicError

from ..helpers import GECKO_POOLS, fetch, to_float
from ..networks import (
    BURN_ADDRESSES,
    ERC20_ABI,
    NATIVE_ETH,
    NETWORKS,
    V3_POOL_ABI,
    V4_STATE_VIEW_ABI,
    WETH_ABI,
)
from . import RPC_ERRORS, open_w3, pool_kind
from .slipstream import SLIP_POOL_ABI

logger = logging.getLogger(__name__)
getcontext().prec = 50
GECKO_PAUSE = 6.5
GECKO_RETRY = 30


async def check_honeypot(token_addr: str, chain_id: int = 8453) -> bool | None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.honeypot.is/v2/IsHoneypot",
                params={"address": token_addr, "chainID": chain_id},
            )
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as e:
        logger.warning(
            "[honeypot.is] no answer for %s (%s)", token_addr, type(e).__name__
        )
        return None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return None

    if (data.get("honeypotResult") or {}).get("isHoneypot"):
        return False
    level = (data.get("summary") or {}).get("riskLevel")
    if level is None:
        return None
    return level < 20


async def fetch_candidates(
    pages: int = 3,
) -> tuple[list[dict[str, Any]], str | None]:
    """GeckoTerminal's trending pools over the last hour (pages pages of them)
    and the busiest pools on each exchange in the network's gecko_dexes (one
    page each), on those exchanges and priced against ETH: WETH, or native ETH
    in a Uniswap v4 pool (named by its 32-byte ID, with "v4" set). One pool per
    token, the deepest. Requests are spaced and a refused one is tried once
    more, to stay inside GeckoTerminal's free limit of about 10 a minute.
    Returns them and the error when no list could be fetched."""
    conf = NETWORKS["Base"]
    weth = conf["weth"].lower()
    dexes = conf.get("gecko_dexes", ("uniswap-v2-base",))
    lists = [
        (GECKO_POOLS.replace("/pools", "/trending_pools") + "?duration=1h&page=", pages)
    ] + [
        (
            GECKO_POOLS.replace("/pools", f"/dexes/{dex}/pools")
            + "?sort=h24_volume_usd_desc&page=",
            1,
        )
        for dex in dexes
    ]

    by_token: dict[str, dict[str, Any]] = {}
    error = None
    sent = 0
    for url, count in lists:
        for page in range(1, count + 1):
            if sent:
                await asyncio.sleep(GECKO_PAUSE)
            sent += 1
            data = await fetch(f"{url}{page}")
            if isinstance(data, dict) and data.get("status") == 429:
                await asyncio.sleep(GECKO_RETRY)
                data = await fetch(f"{url}{page}")

            if not isinstance(data, dict) or data.get("error"):
                if page == 1:
                    status = data.get("status") if isinstance(data, dict) else "?"
                    error = f"fetch failed (status {status})"
                break

            pools = data.get("data", [])
            for pool in pools:
                attr = pool.get("attributes", {})
                rel = pool.get("relationships", {})

                base_ref = rel.get("base_token", {}).get("data", {}).get("id", "")
                quote_ref = rel.get("quote_token", {}).get("data", {}).get("id", "")
                token_addr = base_ref.split("_", 1)[-1] if "_" in base_ref else ""
                quote_addr = quote_ref.split("_", 1)[-1] if "_" in quote_ref else ""
                dex_id = rel.get("dex", {}).get("data", {}).get("id")
                pair_addr = attr.get("address", "")
                is_v4 = len(pair_addr) == 66
                eth_sides = (weth, NATIVE_ETH) if is_v4 else (weth,)
                if (
                    not token_addr.startswith("0x")
                    or quote_addr.lower() not in eth_sides
                    or (dex_id and dex_id not in dexes)
                ):
                    continue

                try:
                    liq_usd = float(attr.get("reserve_in_usd") or 0)
                    fdv_usd = float(attr.get("fdv_usd") or 0)
                    changes = attr.get("price_change_percentage") or {}
                    change_h1 = float(changes.get("h1") or 0)
                    trades_h1 = (attr.get("transactions") or {}).get("h1") or {}
                    signals = {
                        "change_m5": float(changes.get("m5") or 0),
                        "change_h1": change_h1,
                        "change_h24": float(changes.get("h24") or 0),
                        "volume_h1": float(
                            (attr.get("volume_usd") or {}).get("h1") or 0
                        ),
                        "buys_h1": int(trades_h1.get("buys") or 0),
                        "sells_h1": int(trades_h1.get("sells") or 0),
                        "liq_usd": liq_usd,
                        "fdv_usd": fdv_usd,
                    }
                except (TypeError, ValueError, AttributeError):
                    continue
                created_at = attr.get("pool_created_at")
                try:
                    if datetime.fromisoformat(created_at).tzinfo is None:
                        created_at = None
                except (TypeError, ValueError):
                    created_at = None

                key = token_addr.lower()
                if key in by_token and by_token[key]["liq_usd"] >= liq_usd:
                    continue
                by_token[key] = {
                    "token_addr": token_addr,
                    "pair_addr": pair_addr,
                    "symbol": (attr.get("name") or "???").split(" / ")[0],
                    "liq_usd": liq_usd,
                    "fdv_usd": fdv_usd,
                    "change_h1": change_h1,
                    "created_at": created_at,
                    "v4": is_v4,
                    "dex": dex_id,
                    "signals": signals,
                }

            if not pools:
                break

    if not by_token and error:
        return [], error
    return list(by_token.values()), None


async def get_security_audit(
    address: str, chain_id: int
) -> tuple[str, bool, dict[str, Any] | None]:
    url = f"https://api.gopluslabs.io/api/v1/token_security/{chain_id}?contract_addresses={address}"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = (response.json().get("result") or {}).get(address.lower())
            if not data:
                return "no-data", False, None

            def flag(key: str) -> bool:
                return data.get(key) == "1"

            is_verified = flag("is_open_source")
            buy_tax = to_float(data.get("buy_tax"))
            sell_tax = to_float(data.get("sell_tax"))

            owner_addr = (data.get("owner_address") or "").lower()
            is_renounced = owner_addr in (*BURN_ADDRESSES, "")

            trap = any(
                [
                    flag("is_honeypot"),
                    flag("cannot_sell_all"),
                    flag("cannot_buy"),
                    flag("slippage_modifiable"),
                    flag("personal_slippage_modifiable"),
                    flag("trading_cooldown"),
                ]
            )
            risky_owner = any(
                [
                    flag("selfdestruct"),
                    flag("hidden_owner"),
                    flag("owner_change_balance"),
                    flag("can_take_back_ownership"),
                ]
            )
            controls = any(
                [
                    flag("is_mintable"),
                    flag("is_proxy"),
                    flag("transfer_pausable"),
                    flag("is_blacklisted"),
                    flag("is_whitelisted"),
                ]
            )

            top_holder_pct = 0.0
            for h in data.get("holders") or []:
                if (
                    str(h.get("is_locked")) == "1"
                    or str(h.get("is_contract")) == "1"
                    or (h.get("address") or "").lower() in BURN_ADDRESSES
                ):
                    continue
                if (h.get("tag") or "") == "":
                    top_holder_pct = max(
                        top_holder_pct, (to_float(h.get("percent")) or 0.0) * 100
                    )

            if trap:
                status = "honey-pot"
            elif risky_owner:
                status = "risky-owner"
            elif not is_verified:
                status = "unverified"
            elif controls:
                status = "owner-controls"
            elif sell_tax is None or buy_tax is None:
                status = "clear"
            elif sell_tax > 0.10 or buy_tax > 0.10:
                status = "high-tax"
            else:
                status = "clear"

            gp_data = {
                "buy_tax": buy_tax,
                "sell_tax": sell_tax,
                "is_honeypot": trap or risky_owner,
                "top_holder_pct": top_holder_pct,
            }

            return status, is_renounced, gp_data

    except httpx.HTTPError as e:
        logger.warning("[GoPlus] no answer for %s (%s)", address, type(e).__name__)
        return "no-data", False, None
    except Exception as e:
        sentry_sdk.capture_exception(e)
        return "no-data", False, None


async def get_token_metrics(
    pair_data: dict[str, Any], network_conf: dict[str, Any]
) -> dict[str, Any]:
    stats = {
        "price_eth": "0.000000000000000000",
        "liq_eth": "0.000000000000000000",
        "mcap_eth": "0.000000000000000000",
        "ratio": 0.0,
        "supply": 0,
        "decimals": 18,
        "success": False,
    }

    try:
        w3 = await open_w3(network_conf)

        token_addr = Web3.to_checksum_address(pair_data["target_address"])
        token_contract = w3.eth.contract(address=token_addr, abi=ERC20_ABI)

        if pair_data.get("pool_key"):
            state = w3.eth.contract(
                address=Web3.to_checksum_address(network_conf["v4_state_view"]),
                abi=V4_STATE_VIEW_ABI,
            )
            pool_id = bytes.fromhex(pair_data["pair_address"].removeprefix("0x"))
            slot0, liquidity, supply, dec = await asyncio.gather(
                state.functions.getSlot0(pool_id).call(),
                state.functions.getLiquidity(pool_id).call(),
                token_contract.functions.totalSupply().call(),
                token_contract.functions.decimals().call(),
            )
            d_supply = Decimal(supply) / Decimal(10**dec)
            root = Decimal(slot0[0]) / Decimal(2**96)
            price_eth = d_weth = Decimal(0)
            if root > 0:
                if pair_data["pool_key"].split(",")[0].lower() == token_addr.lower():
                    price_eth = root**2 * Decimal(10**dec) / Decimal(10**18)
                    d_weth = Decimal(liquidity) * root / Decimal(10**18)
                else:
                    price_eth = Decimal(10**dec) / (root**2 * Decimal(10**18))
                    d_weth = Decimal(liquidity) / root / Decimal(10**18)
        else:
            pair_addr = Web3.to_checksum_address(pair_data["pair_address"])
            weth_addr = Web3.to_checksum_address(network_conf["weth"])
            weth_contract = w3.eth.contract(address=weth_addr, abi=WETH_ABI)

            p_weth, p_token, supply, dec = await asyncio.gather(
                weth_contract.functions.balanceOf(pair_addr).call(),
                token_contract.functions.balanceOf(pair_addr).call(),
                token_contract.functions.totalSupply().call(),
                token_contract.functions.decimals().call(),
            )

            d_weth = Decimal(p_weth) / Decimal(10**18)
            d_token = Decimal(p_token) / Decimal(10**dec)
            d_supply = Decimal(supply) / Decimal(10**dec)

            price_eth = Decimal(0)
            _, fee, slip = await pool_kind(w3, network_conf, pair_addr)
            if fee is None and not slip:
                if d_token > 0:
                    price_eth = d_weth / d_token
            else:
                pool = w3.eth.contract(
                    address=pair_addr, abi=SLIP_POOL_ABI if slip else V3_POOL_ABI
                )
                slot0, token0 = await asyncio.gather(
                    pool.functions.slot0().call(), pool.functions.token0().call()
                )
                raw = Decimal(slot0[0]) ** 2 / Decimal(2**192)
                if raw > 0:
                    if token0.lower() == token_addr.lower():
                        price_eth = raw * Decimal(10**dec) / Decimal(10**18)
                    else:
                        price_eth = Decimal(10**dec) / (raw * Decimal(10**18))

        if price_eth > 0 and d_weth > 0:
            mcap_eth = price_eth * d_supply
            ratio = ((d_weth * 2) / mcap_eth) * 100

            stats.update(
                {
                    "price_eth": f"{price_eth:.18f}",
                    "liq_eth": f"{d_weth:.18f}",
                    "mcap_eth": f"{mcap_eth:.18f}",
                    "ratio": float(ratio),
                    "supply": float(d_supply),
                    "decimals": dec,
                    "success": True,
                }
            )

    except (*RPC_ERRORS, BadFunctionCallOutput, ContractLogicError) as e:
        logger.warning(
            "[RPC] couldn't read pool %s (%s)",
            pair_data.get("pair_address"),
            type(e).__name__,
        )
    except Exception as e:
        sentry_sdk.capture_exception(e)

    return stats
