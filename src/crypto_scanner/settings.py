"""Start-up settings, saved options and the Token Monitor's mode."""

import os
from types import SimpleNamespace
from typing import Any

SECRETS = (
    "password_hash",
    "secret_key",
    "push_key",
    "private_key",
    "alchemy_api_key",
    "ankr_api_key",
    "db_url",
)

ENV_VARS = {
    "password_hash": "PASSWORD_HASH",
    "secret_key": "SECRET_KEY",
    "push_key": "PUSH_KEY",
    "db_url": "DB_URL",
    "wallet_address": "WALLET_ADDRESS",
    "private_key": "PRIVATE_KEY",
    "alchemy_api_key": "ALCHEMY_API_KEY",
    "ankr_api_key": "ANKR_API_KEY",
    "timezone": "TIMEZONE",
    "mode": "MODE",
    "test_mode": "TEST_MODE",
    "db_dashboard_url": "DB_DASHBOARD_URL",
}


class Settings(SimpleNamespace):
    def __repr__(self) -> str:
        shown = {k: ("***" if k in SECRETS and v else v) for k, v in vars(self).items()}
        return f"Settings({shown})"


SETTINGS = Settings(
    password_hash=None,
    secret_key=None,
    push_key=None,
    signed_in=None,
    login_url=None,
    home_url=None,
    home_name=None,
    devices_url=None,
    notify=None,
    db_url=None,
    wallet_address=None,
    private_key=None,
    alchemy_api_key=None,
    ankr_api_key=None,
    timezone="Europe/London",
    mode=None,
    test_mode=False,
    env_prefix="",
    db_dashboard_url=None,
)

MODE_OFF, MODE_WATCH, MODE_LIVE = 0, 1, 2
MODE_NAMES = {MODE_OFF: "Off", MODE_WATCH: "Watch", MODE_LIVE: "Live"}
MODE_ICONS = {MODE_OFF: "pause", MODE_WATCH: "watch", MODE_LIVE: "coins"}

OPTION_DEFAULTS = {
    "mode": MODE_OFF,
    "buy_amount_eth": 0.001,
    "max_positions": 3,
    "slippage": 5.0,
    "min_eth_balance": 0.01,
    "max_top_holder_pct": 10.0,
    "token_monitor_interval": 60,
    "min_liq_usd": 250000.0,
    "min_momentum_h1": 3.0,
    "max_fdv_usd": 25000000.0,
    "min_pool_age_hours": 24.0,
    "repick_days": 3.0,
    "sell_monitor_interval": 1,
    "take_profit_percent": 100,
    "half_sell_percent": 30.0,
    "stop_loss_percent": 25,
    "trailing_stop_percent": 20.0,
    "trailing_start_percent": 20.0,
    "rug_liq_threshold": 30,
    "dead_token_threshold": 2.0,
    "dead_token_hours": 6.0,
    "max_hold_hours": 24.0,
    "never_up_hours": 6.0,
    "profit_floor_percent": 1.0,
    "health_check_interval": 60,
    "keep_days": 30,
    "db_cleanup_mb": 4.0,
    "eth_bal_snapshot": 0.0,
    "eth_bal_snapshot_ts": 0.0,
}

OPTIONS = dict(OPTION_DEFAULTS)
ACCESS: dict[str, list[dict[str, Any]]] = {
    "devices": [],
    "passkeys": [],
    "phones": [],
    "alerts": [],
}


def option_value(name: str, raw: Any) -> float:
    default = OPTION_DEFAULTS[name]
    try:
        return type(default)(float(raw))
    except (TypeError, ValueError):
        return default


def setup(env_prefix: str = "", **options: Any) -> None:
    unknown = set(options) - set(vars(SETTINGS)) | ({"env_prefix"} & set(options))
    if unknown:
        raise TypeError(f"Unknown scanner settings: {sorted(unknown)}")
    SETTINGS.env_prefix = env_prefix
    for name, var in ENV_VARS.items():
        value = os.environ.get(f"{env_prefix}{var}")
        if value:
            setattr(SETTINGS, name, value)
    for name, value in options.items():
        setattr(SETTINGS, name, value)


def forced_mode() -> int | None:
    if str(SETTINGS.test_mode).lower() in ("1", "true", "yes", "on"):
        return MODE_OFF
    names = {"off": MODE_OFF, "watch": MODE_WATCH, "live": MODE_LIVE}
    return names.get(str(SETTINGS.mode or "").strip().lower())


def current_mode() -> int:
    saved = int(OPTIONS.get("mode", MODE_OFF) or 0)
    forced = forced_mode()
    return saved if forced is None else min(saved, forced)


GROUPS = {
    "trading": (
        "Trading",
        ["buy_amount_eth", "max_positions", "slippage", "min_eth_balance"],
    ),
    "buying": (
        "What to Buy",
        [
            "min_liq_usd",
            "min_momentum_h1",
            "max_fdv_usd",
            "min_pool_age_hours",
            "repick_days",
            "max_top_holder_pct",
        ],
    ),
    "selling": (
        "Selling",
        [
            "take_profit_percent",
            "half_sell_percent",
            "stop_loss_percent",
            "trailing_stop_percent",
            "trailing_start_percent",
            "profit_floor_percent",
            "rug_liq_threshold",
            "dead_token_threshold",
            "dead_token_hours",
            "never_up_hours",
            "max_hold_hours",
        ],
    ),
    "schedule": (
        "Schedule & Upkeep",
        [
            "sell_monitor_interval",
            "token_monitor_interval",
            "health_check_interval",
            "keep_days",
            "db_cleanup_mb",
        ],
    ),
}

LABELS = {
    "mode": ("Token Monitor", ""),
    "buy_amount_eth": ("Buy Amount", "ETH"),
    "max_positions": ("Max Positions", ""),
    "slippage": ("Slippage", "%"),
    "min_eth_balance": ("Minimum Balance", "ETH"),
    "max_top_holder_pct": ("Max Top Holder", "%"),
    "min_liq_usd": ("Min Liquidity", "USD"),
    "min_momentum_h1": ("Min 1h Momentum", "%"),
    "max_fdv_usd": ("Max FDV", "USD"),
    "min_pool_age_hours": ("Min Pool Age", "h"),
    "repick_days": ("Pick Again After", "days"),
    "take_profit_percent": ("Take Profit", "%"),
    "half_sell_percent": ("Sell Half At", "%"),
    "stop_loss_percent": ("Stop Loss", "%"),
    "trailing_stop_percent": ("Trailing Stop", "%"),
    "trailing_start_percent": ("Trailing Stop From", "%"),
    "rug_liq_threshold": ("Rug Liquidity Drop", "%"),
    "dead_token_threshold": ("Dead Token Move", "%"),
    "dead_token_hours": ("Dead Token After", "h"),
    "max_hold_hours": ("Max Hold", "h"),
    "never_up_hours": ("Sell If Never Up After", "h"),
    "profit_floor_percent": ("Keep At Least", "%"),
    "sell_monitor_interval": ("Sell Monitor", "min"),
    "token_monitor_interval": ("Token Monitor", "min"),
    "health_check_interval": ("Health Check", "min"),
    "keep_days": ("Keep History For", "days"),
    "db_cleanup_mb": ("Auto-clean Database At", "MB"),
}

LIMITS = {
    "buy_amount_eth": (0.00001, 10),
    "max_positions": (1, 50),
    "slippage": (0, 50),
    "min_eth_balance": (0, 10),
    "max_top_holder_pct": (1, 100),
    "min_liq_usd": (0, None),
    "min_momentum_h1": (0, 100),
    "max_fdv_usd": (0, None),
    "min_pool_age_hours": (0, 8760),
    "repick_days": (0, 365),
    "take_profit_percent": (1, 1000),
    "half_sell_percent": (0, 1000),
    "stop_loss_percent": (1, 100),
    "trailing_stop_percent": (1, 100),
    "trailing_start_percent": (1, 1000),
    "rug_liq_threshold": (1, 100),
    "dead_token_threshold": (0.1, 10),
    "dead_token_hours": (1, 168),
    "max_hold_hours": (0, 720),
    "never_up_hours": (0, 720),
    "profit_floor_percent": (0, 1000),
    "sell_monitor_interval": (1, 10080),
    "token_monitor_interval": (1, 10080),
    "health_check_interval": (1, 10080),
    "keep_days": (0, 3650),
    "db_cleanup_mb": (0.5, 1000),
}


MODE_HELP = {
    MODE_OFF: "doesn't run.",
    MODE_WATCH: "finds and checks tokens and says what it would buy, but never buys.",
    MODE_LIVE: "buys with your wallet.",
}
SELLING_NOTE = (
    "Open positions keep selling on your rules while the monitor is on Watch or "
    "Live. With it Off, nothing is bought or sold."
)
