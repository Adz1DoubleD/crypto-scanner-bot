"""The Trending Token Monitor: buys established pools with strong momentum, on
Uniswap v2, v3 and v4 and Aerodrome."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import sentry_sdk

from ..constants import PAIR_LABELS
from ..db.tokens import tokens_get_by_status, tokens_position_add, tokens_trending_add
from ..helpers import escape_markdown
from ..networks import NETWORKS, V4_HOOKS
from ..settings import MODE_LIVE, OPTIONS, current_mode
from ..w3 import RPC_ERRORS, open_w3, pool_kind
from ..w3.audit import (
    check_honeypot,
    fetch_candidates,
    get_security_audit,
    get_token_metrics,
)
from ..w3.tools import dex_name, fetch_eth_usd_price, trade_result
from ..w3.trade import execute_buy, simulate_sell
from ..w3.v4trade import execute_v4_buy, pool_key_for, simulate_v4

logger = logging.getLogger(__name__)
TRENDING_RUN: dict[str, Any] = {}


async def run_trending_monitor() -> dict[str, Any]:
    s = OPTIONS
    conf = NETWORKS["Base"]

    min_liq_usd = float(s.get("trending_min_liq_usd", 250_000))
    min_momentum = float(s.get("trending_min_momentum_h1", 3.0))
    max_fdv = float(s.get("trending_max_fdv_usd", 25_000_000) or 0)
    max_positions = int(s.get("max_positions", 5))
    buy_amount = float(s.get("buy_amount_eth", 0.0001))
    max_holder = float(s.get("max_top_holder_pct", 10))

    positions = [
        p
        for p in (await tokens_get_by_status(status=None, table="positions")) or []
        if isinstance(p, dict)
    ]
    held = [p for p in positions if p.get("status") == "monitoring"]
    traded_addrs = {(p.get("target_address") or "").lower() for p in positions}
    if current_mode("trending") != MODE_LIVE:
        traded_addrs |= {
            (p.get("target_address") or "").lower()
            for p in await tokens_get_by_status(status="watched", table="tokens") or []
            if isinstance(p, dict)
        }

    candidates, fetch_error = await fetch_candidates()
    now = datetime.now(timezone.utc)
    TRENDING_RUN.update(at=now, fetched=len(candidates), error=fetch_error)
    min_age = timedelta(hours=float(s.get("trending_min_pool_age_hours", 24) or 0))

    picks = sorted(
        (
            c
            for c in candidates
            if c["liq_usd"] >= min_liq_usd
            and c["change_h1"] >= min_momentum
            and not (max_fdv and c.get("fdv_usd", 0) > max_fdv)
            and c["token_addr"].lower() not in traded_addrs
            and (
                not min_age
                or (
                    c.get("created_at")
                    and now - datetime.fromisoformat(c["created_at"]) >= min_age
                )
            )
        ),
        key=lambda c: c["change_h1"],
        reverse=True,
    )

    scan = [
        "📈 *Trending Token Monitor*\n",
        f"🔎 Fetched: `{len(candidates)}` pools",
        f"🎯 Found: `{len(picks)}`",
    ]
    if fetch_error:
        scan.append(f"⚠️ Error: `{fetch_error}`")

    slots = max_positions - len(held)
    if slots <= 0:
        return {
            "text": "\n".join(
                scan + ["", f"⏸️ At max positions ({len(held)}/{max_positions})"]
            ),
            "charts": [],
        }

    if not picks:
        return {"text": "\n".join(scan + ["", "🚫 Nothing to buy"]), "charts": []}

    eth_usd = await fetch_eth_usd_price()
    if not eth_usd:
        return {
            "text": "\n".join(
                scan + ["", "⚠️ Couldn't read the ETH price, so nothing was checked"]
            ),
            "charts": [],
        }
    passed = 0
    bought = 0
    results = []
    charts = []
    buys = []
    watched = []
    failed = []
    for c in picks:
        if bought >= slots:
            break
        token_addr = c["token_addr"]
        symbol = escape_markdown(c["symbol"])
        try:
            pool_key = (
                await pool_key_for(conf, c["pair_addr"], c.get("created_at"))
                if c.get("v4")
                else None
            )
            hook = pool_key.split(",")[4].lower() if pool_key else None
            unknown_cl = (
                "slipstream" in (c.get("dex") or "")
                and not (await pool_kind(await open_w3(conf), conf, c["pair_addr"]))[2]
            )
            pool = await get_token_metrics(
                {
                    "pair_address": c["pair_addr"],
                    "target_address": token_addr,
                    "pool_key": pool_key,
                },
                conf,
            )
            onchain_usd = float(pool.get("liq_eth") or 0) * 2 * eth_usd
            sec_status, is_renounced, gp_data = await get_security_audit(
                token_addr, conf["chain_id"]
            )
            is_safe = await check_honeypot(token_addr, conf["chain_id"])
            sellable = (
                await simulate_v4(conf, pool_key, token_addr, buy_amount)
                if pool_key
                else await simulate_sell(conf, token_addr, c["pair_addr"])
            )
            if is_safe is None:
                is_safe = sellable
            tax_pct = max(
                float((gp_data or {}).get(side) or 0) * 100
                for side in ("buy_tax", "sell_tax")
            )

            if c.get("v4") and pool_key is None:
                status, detail = "metrics-rejected", "v4 pool not found"
            elif hook is not None and hook not in V4_HOOKS:
                status, detail = "unknown-hook", ""
            elif unknown_cl:
                status, detail = "metrics-rejected", "Slipstream version not supported"
            elif not pool.get("success"):
                status, detail = "metrics-rejected", "pool can't be read"
            elif onchain_usd < min_liq_usd:
                status, detail = "low-liquidity", f"${onchain_usd:,.0f} in the pool"
            elif sellable is False:
                status, detail = "honey-pot", "can't sell"
            elif is_safe is False:
                status, detail = "honey-pot", "honeypot.is"
            elif sellable is None:
                status, detail = "sell-unchecked", "couldn't check the sale"
            elif gp_data is None:
                status, detail = "no-data", ""
            elif tax_pct > 10:
                status, detail = "high-tax", f"{tax_pct:.0f}% tax"
            elif sec_status not in ("clear", "owner-controls"):
                status, detail = sec_status, ""
            elif gp_data.get("top_holder_pct", 0) > max_holder:
                status = "whale"
                detail = f"{gp_data['top_holder_pct']:.0f}% in one wallet"
            else:
                status, detail = None, ""

            if status:
                await tokens_trending_add(
                    token_addr, c["pair_addr"], c["symbol"], status
                )
                label = PAIR_LABELS.get(status, status)
                text = f"{label} ({detail})" if detail else label
                results.append(f"🚫 {symbol} — {escape_markdown(text)}")
                continue

            passed += 1
            if current_mode("trending") != MODE_LIVE:
                await tokens_trending_add(
                    token_addr, c["pair_addr"], c["symbol"], "watched"
                )
                await tokens_position_add(
                    {
                        "target_address": token_addr,
                        "pair_address": c["pair_addr"],
                        "pool_key": pool_key,
                        "symbol": c["symbol"],
                        "network": "Base",
                        "eth_spent": buy_amount,
                        "status": "paper",
                    },
                    pool,
                    sec_status,
                    is_renounced,
                    gp_data,
                )
                watched.append(
                    f"${symbol} · {c['change_h1']:+.1f}% 1h · ${c['liq_usd']:,.0f}"
                )
                results.append(f"👀 {watched[-1]} · would buy")
                continue
            buy_tax = (gp_data or {}).get("buy_tax")
            tx_hash, buy_error = (
                await execute_v4_buy(
                    conf, pool_key, token_addr, buy_amount, buy_tax=buy_tax
                )
                if pool_key
                else await execute_buy(
                    conf, token_addr, buy_amount, c["pair_addr"], buy_tax=buy_tax
                )
            )
            if not tx_hash:
                failed.append(f"❌ {symbol} — {escape_markdown(buy_error)}")
                results.append(failed[-1])
                continue

            entry = {
                "target_address": token_addr,
                "pair_address": c["pair_addr"],
                "pool_key": pool_key,
                "symbol": c["symbol"],
                "network": "Base",
                "buy_tx": tx_hash,
                "eth_spent": ((await trade_result(conf, tx_hash)) or {}).get(
                    "eth_spent"
                ),
            }
            metrics = await get_token_metrics(entry, conf)
            await tokens_position_add(entry, metrics, sec_status, is_renounced, gp_data)
            await tokens_trending_add(
                token_addr, c["pair_addr"], c["symbol"], "monitoring"
            )
            bought += 1
            charts.append((c["symbol"], c["pair_addr"]))
            liq = c["liq_usd"]
            liq_short = f"${liq / 1e6:.1f}M" if liq >= 1e6 else f"${liq / 1e3:.0f}k"
            dex = await dex_name(conf, c["pair_addr"], short=True)
            buys.append(
                f"${symbol} · {c['change_h1']:+.1f}% 1h · {liq_short}"
                + (f" · {dex}" if dex else "")
            )
            results.append(
                f"✅ ${symbol} ({c['change_h1']:+.1f}% / ${c['liq_usd']:,.0f})"
            )

        except Exception as e:
            if isinstance(e, RPC_ERRORS):
                logger.warning(
                    "[RPC] Trending buy of %s failed (%s)", token_addr, type(e).__name__
                )
            else:
                sentry_sdk.capture_exception(e)
            failed.append(f"⚠️ {symbol} — {escape_markdown(e)}")
            results.append(failed[-1])

    scan += [
        f"🛡️ Passed: `{passed}`",
        f"🛒 Bought: `{bought}` ({len(held) + bought}/{max_positions} positions)",
    ]
    return {
        "text": "\n".join(scan + [""] + results),
        "charts": charts,
        "buys": buys,
        "watched": watched,
        "failed": failed,
        "positions": (len(held) + bought, max_positions),
    }
