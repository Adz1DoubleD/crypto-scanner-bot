"""The wallet balances screen."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from ..networks import NETWORKS
from ..settings import SETTINGS
from ..w3.tools import wallet_balances


async def balances_block(brief: bool = False) -> dict:
    """The wallet's ETH balance on each network as a block."""
    wallet = await wallet_balances()
    eth_usd = wallet["eth_usd"]

    buttons = []
    body = ""
    for name, eth_val in wallet["networks"]:
        if eth_val is not None:
            body += f" ├ {name}: {eth_val:.4f} ETH (${eth_val * eth_usd:.2f})\n"
            base = NETWORKS.get(name, {}).get("scan", "").replace("/tx/", "")
            buttons.append(
                InlineKeyboardButton(
                    f"View {name}", url=f"{base}/address/{SETTINGS.wallet_address}"
                )
            )
        else:
            body += f" ├ {name}: ⚠️ Connection Error\n"

    total_eth = wallet["total"]
    body += f" └ *Total: {total_eth:.4f} ETH (${total_eth * eth_usd:.2f})*\n"

    delta = wallet["delta"]
    delta_str = f" ({delta:+.2f}% 24h)" if delta is not None else ""

    text = f" ₿ *Crypto*{delta_str}\n" + body + "\n"

    kb = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]

    kb.append([InlineKeyboardButton("🔄 Refresh", callback_data="scanner:balances")])
    kb.append([InlineKeyboardButton("❌ Close", callback_data="cancel")])

    return {
        "text": text,
        "reply_markup": InlineKeyboardMarkup(kb),
        "parse_mode": "Markdown",
        "disable_web_page_preview": True,
    }
