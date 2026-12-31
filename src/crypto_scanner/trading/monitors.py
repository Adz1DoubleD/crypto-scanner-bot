"""The position monitor: it follows every open position, real or a Watch pick,
and sells on your rules."""

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

import sentry_sdk

from ..db.tokens import (
    tokens_get_by_status,
    tokens_mark_completed,
    tokens_position_update,
)
from ..helpers import escape_markdown
from ..networks import NETWORKS
from ..settings import OPTIONS
from ..w3 import RPC_ERRORS
from ..w3.audit import check_honeypot, get_security_audit, get_token_metrics
from ..w3.tools import trade_result
from ..w3.trade import execute_sell

logger = logging.getLogger(__name__)
_NO_ENTRY_WARNED: set[int] = set()


PAPER_CHECK_SECONDS = 270
_PAPER_CHECKED: dict[int, float] = {}


async def run_sell_monitor() -> dict[str, Any]:
    """Follow every open position, real or a Watch pick, and sell on your
    rules. It runs while the Token Monitor is on."""
    active_positions = await tokens_get_by_status(
        status="monitoring", table="positions"
    )
    s = OPTIONS
    sells: list[str] = []
    losses: list[str] = []
    paper: list[str] = []
    active_positions = list(active_positions or []) + list(
        await tokens_get_by_status(status="paper", table="positions") or []
    )
    open_ids = {p["id"] for p in active_positions if isinstance(p, dict)}
    for pid in set(_PAPER_CHECKED) - open_ids:
        del _PAPER_CHECKED[pid]
    _NO_ENTRY_WARNED.intersection_update(open_ids)

    if not active_positions:
        return {"sells": sells, "losses": losses, "paper": paper}

    for pos in active_positions:
        if not isinstance(pos, dict):
            continue

        pid = pos["id"]
        token_addr = pos["target_address"]
        symbol = escape_markdown(pos.get("symbol") or "???")
        tracked_at = pos.get("tracked_at")
        has_tx = bool(pos.get("buy_tx"))
        is_paper = pos.get("status") == "paper"
        if is_paper:
            last = _PAPER_CHECKED.get(pid)
            if last is not None and time.monotonic() - last < PAPER_CHECK_SECONDS:
                continue
            _PAPER_CHECKED[pid] = time.monotonic()

        try:
            network_conf = NETWORKS.get(pos.get("network") or "Base")
            if network_conf is None:
                continue

            new_metrics = await get_token_metrics(pos, network_conf)
            if not new_metrics.get("success"):
                continue

            try:
                new_price = float(new_metrics.get("price_eth", 0))
                new_liq = float(new_metrics.get("liq_eth", 0))
                entry_price = float(pos.get("entry_price_eth", 0))
                entry_liq = float(pos.get("entry_liq_eth", 0))

                if entry_price <= 0 or entry_liq <= 0:
                    raise ValueError("entry price or liquidity is zero")
            except (TypeError, ValueError) as e:
                if pid not in _NO_ENTRY_WARNED:
                    _NO_ENTRY_WARNED.add(pid)
                    sentry_sdk.capture_exception(e)
                    sells.append(
                        f"⚠️ ${symbol} · no entry price, not monitored — "
                        "sell or remove it"
                    )
                continue

            pnl = round(((new_price - entry_price) / entry_price * 100), 2)
            liq_change = round(((new_liq - entry_liq) / entry_liq * 100), 2)

            spent = float(pos.get("eth_spent") or 0)
            half_eth = pos.get("half_eth")
            amount = None
            if is_paper:
                amount = int(spent / entry_price * 10 ** int(pos.get("decimals") or 18))
                amount //= 2 if half_eth is not None else 1
            worth, _ = (
                await execute_sell(network_conf, pos, quote=True, amount=amount)
                if spent and (has_tx or is_paper)
                else (None, None)
            )
            if worth is not None:
                pnl = round(
                    (worth / 1e18 + float(half_eth or 0) - spent) / spent * 100, 2
                )

            tp_trigger = float(s.get("take_profit_percent", 100))
            sl_trigger = float(s.get("stop_loss_percent", 25))
            rug_trigger = float(s.get("rug_liq_threshold", 30))
            trailing_sl = float(s.get("trailing_stop_percent", 20))
            trailing_start = float(s.get("trailing_start_percent", 20))
            peak_pnl = float(pos.get("peak_pnl_percent") or 0)
            dead_hours = float(s.get("dead_token_hours", 6))
            dead_threshold = float(s.get("dead_token_threshold", 2.0))
            half_at = float(s.get("half_sell_percent", 30) or 0)
            max_hold = float(s.get("max_hold_hours", 24) or 0)
            never_up = float(s.get("never_up_hours", 6) or 0)
            floor = float(s.get("profit_floor_percent", 1) or 0)

            should_sell = False
            is_rug = False
            age_hours = 0

            if tracked_at:
                if not tracked_at.tzinfo:
                    tracked_at = tracked_at.replace(tzinfo=timezone.utc)
                age_hours = (
                    datetime.now(timezone.utc) - tracked_at
                ).total_seconds() / 3600

            sec_status = pos.get("current_sec_status")
            is_renounced = pos.get("is_renounced")
            gp_data = None
            is_safe: bool | None = True

            try:
                sec_status, is_renounced, gp_data = await get_security_audit(
                    token_addr, network_conf["chain_id"]
                )
                is_safe = await check_honeypot(token_addr, network_conf["chain_id"])
            except Exception as sec_e:
                sentry_sdk.capture_exception(sec_e)

            is_honeypot_detected = (
                is_safe is False or (gp_data and gp_data.get("is_honeypot"))
            ) and pos.get("entry_sec_status") != "honey-pot"

            if not is_paper:
                await tokens_position_update(
                    new_metrics, pnl, liq_change, sec_status, is_renounced, pid, gp_data
                )

            if is_honeypot_detected and not is_paper:
                tx_hash, error = (
                    await execute_sell(network_conf, pos) if has_tx else (None, None)
                )
                if error == "PENDING":
                    continue
                if tx_hash:
                    result = await trade_result(
                        network_conf, pos["buy_tx"], tx_hash, earlier_eth=half_eth
                    )
                    await tokens_mark_completed(
                        token_addr, sell_tx=tx_hash, **(result or {})
                    )
                    real_pnl = result["pnl"] if result else pnl
                    (losses if real_pnl < 0 else sells).append(
                        f"☠️ ${symbol} · honeypot flagged, sold · {real_pnl:+.2f}%"
                    )
                elif error == "No token balance":
                    await tokens_mark_completed(token_addr, pnl=pnl)
                    sells.append(f"📝 ${symbol} · no tokens left, closed · {pnl:+.2f}%")
                else:
                    written_off = await trade_result(
                        network_conf, pos.get("buy_tx"), earlier_eth=half_eth
                    ) or {"pnl": -100.0}
                    await tokens_mark_completed(token_addr, **written_off)
                    losses.append(
                        f"☠️ ${symbol} · honeypot detected · {written_off['pnl']:+g}%"
                    )
                continue

            is_dead = (
                age_hours >= dead_hours
                and abs(pnl) < dead_threshold
                and peak_pnl < dead_threshold
                and abs(liq_change) < dead_threshold
            )

            reason = None
            if is_honeypot_detected:
                reason = "honeypot flagged"
            elif is_dead:
                reason = "dead token"
            elif liq_change <= -rug_trigger:
                is_rug = True
                reason = "rug"
            elif pnl >= tp_trigger:
                reason = "take-profit"
            elif pnl <= -sl_trigger:
                reason = "stop-loss"
            elif half_eth is not None and pnl <= 0:
                reason = "break-even"
            elif peak_pnl >= trailing_start and (peak_pnl - pnl) >= trailing_sl:
                reason = "trailing-stop"
            elif floor > 0 and peak_pnl >= trailing_start and pnl <= floor:
                reason = "kept profit"
            elif 0 < never_up <= age_hours and max(peak_pnl, pnl) < dead_threshold:
                reason = "never rose"
            elif 0 < max_hold <= age_hours:
                reason = "max hold"
            should_sell = reason is not None

            if is_paper:
                worth_eth = (worth or 0) / 1e18
                half = not should_sell and half_eth is None and 0 < half_at <= pnl
                await tokens_position_update(
                    new_metrics,
                    pnl,
                    liq_change,
                    sec_status,
                    is_renounced,
                    pid,
                    gp_data,
                    half_eth=worth_eth / 2 if half else None,
                )
                if half:
                    paper.append(f"${symbol} · would sell half · {pnl:+.2f}%")
                elif should_sell:
                    await tokens_mark_completed(
                        token_addr,
                        pnl=pnl,
                        eth_spent=spent,
                        eth_received=worth_eth + float(half_eth or 0),
                        status="paper-closed",
                    )
                    paper.append(f"${symbol} · {reason} · {pnl:+.2f}%")
                continue

            if (
                not should_sell
                and has_tx
                and half_eth is None
                and half_at > 0
                and pnl >= half_at
            ):
                tx_hash, error = await execute_sell(network_conf, pos, half=True)
                if tx_hash:
                    result = await trade_result(network_conf, pos["buy_tx"], tx_hash)
                    await tokens_position_update(
                        new_metrics,
                        pnl,
                        liq_change,
                        sec_status,
                        is_renounced,
                        pid,
                        gp_data,
                        half_eth=result["eth_received"] if result else 0,
                        eth_spent=result["eth_spent"] if result else None,
                    )
                    sells.append(f"${symbol} · sold half · {pnl:+.2f}%")
                    continue

            if should_sell:
                if not has_tx:
                    await tokens_mark_completed(token_addr, pnl=0)
                    sells.append(f"📝 ${symbol} · {reason}, no buy tx · 0%")
                    continue

                tx_hash, error = await execute_sell(network_conf, pos)

                if error and "TRANSFER_FROM_FAILED" in error:
                    written_off = await trade_result(
                        network_conf, pos.get("buy_tx"), earlier_eth=half_eth
                    ) or {"pnl": -100.0}
                    await tokens_mark_completed(token_addr, **written_off)
                    losses.append(
                        f"💀 ${symbol} · unsellable · {written_off['pnl']:+g}%"
                    )
                    continue

                if error == "No token balance":
                    await tokens_mark_completed(token_addr, pnl=pnl)
                    sells.append(f"📝 ${symbol} · no tokens left, closed · {pnl:+.2f}%")
                    continue

                if tx_hash:
                    result = await trade_result(
                        network_conf, pos["buy_tx"], tx_hash, earlier_eth=half_eth
                    )
                    await tokens_mark_completed(
                        token_addr, sell_tx=tx_hash, **(result or {})
                    )
                    real_pnl = result["pnl"] if result else pnl
                    (losses if real_pnl < 0 else sells).append(
                        f"${symbol} · {reason} · {real_pnl:+.2f}%"
                    )
                    continue
                if is_rug and error != "PENDING":
                    written_off = await trade_result(
                        network_conf, pos.get("buy_tx"), earlier_eth=half_eth
                    ) or {"pnl": -100.0}
                    await tokens_mark_completed(token_addr, **written_off)
                    losses.append(
                        f"🚨 ${symbol} · rug, sell failed · {written_off['pnl']:+g}%"
                    )
                    continue

            await asyncio.sleep(0.5)

        except RPC_ERRORS as e:
            logger.warning(
                "[RPC] couldn't check position %s (%s)", token_addr, type(e).__name__
            )
        except Exception as e:
            sentry_sdk.capture_exception(e)

    return {"sells": sells, "losses": losses, "paper": paper}


async def run_sell_all() -> str:
    rows = await tokens_get_by_status(status="monitoring", table="positions") or []
    seen = set()
    sold, skipped, failed = [], [], []

    for pos in rows:
        if not isinstance(pos, dict):
            continue
        addr = (pos.get("target_address") or "").lower()
        conf = NETWORKS.get(pos.get("network") or "Base")
        if not addr or addr in seen or not conf:
            continue
        seen.add(addr)
        symbol = escape_markdown(pos.get("symbol") or "???")

        try:
            tx_hash, error = await execute_sell(conf, pos, skip_dust=True)
        except Exception as e:
            if isinstance(e, RPC_ERRORS):
                logger.warning("[RPC] sale of %s failed (%s)", addr, type(e).__name__)
            else:
                sentry_sdk.capture_exception(e)
            failed.append(f"❌ ${symbol} — {escape_markdown(e)}")
            continue

        if tx_hash:
            result = await trade_result(
                conf, pos.get("buy_tx"), tx_hash, earlier_eth=pos.get("half_eth")
            )
            await tokens_mark_completed(
                pos["target_address"], sell_tx=tx_hash, **(result or {})
            )
            sold.append(f"✅ ${symbol} sold")
        elif error == "dust":
            skipped.append(f"🧹 ${symbol} — worth less than the gas")
        elif error == "PENDING":
            skipped.append(f"⏳ ${symbol} — sell sent, not confirmed yet")
        elif error != "No token balance":
            failed.append(f"❌ ${symbol} — {escape_markdown(error)}")

    lines = sold + skipped + failed
    if not lines:
        return "💼 *Sell All*\n\nNothing left in the wallet to sell."
    return "💼 *Sell All*\n\n" + "\n".join(lines)
