"""Creating the tables and loading the saved settings on start."""

import json
from datetime import timezone

from ..settings import (
    ACCESS,
    OPTION_DEFAULTS,
    OPTIONS,
    option_value,
)
from .core import db_session

RETIRED_OPTIONS = (
    "buy_alerts_enabled",
    "profit_alerts_enabled",
    "loss_alerts_enabled",
    "watch_alerts_enabled",
    "new_mode",
    "v4_mode",
    "new_monitor_interval",
    "audit_cooldown",
    "auto_audit_max",
    "max_audits",
    "min_liquidity_eth",
    "min_ratio_percent",
    "min_lp_locked_pct",
)


async def init_scanner_db() -> None:
    async with db_session() as cur:
        await cur.execute("SHOW TABLES LIKE 'tokens'")
        if not await cur.fetchone():
            await cur.execute("""
                CREATE TABLE tokens (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    target_address VARCHAR(42) UNIQUE,
                    pair_address VARCHAR(66),
                    symbol VARCHAR(20),
                    network VARCHAR(50),
                    status VARCHAR(50) DEFAULT 'pending',
                    found_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX (status)
                )
            """)

        await cur.execute("SHOW COLUMNS FROM tokens LIKE 'source'")
        if await cur.fetchone():
            await cur.execute("DELETE FROM tokens WHERE source <> 'trending'")
            await cur.execute("ALTER TABLE tokens DROP COLUMN source")

        await cur.execute("SHOW COLUMNS FROM tokens LIKE 'retry_count'")
        if await cur.fetchone():
            await cur.execute(
                "ALTER TABLE tokens MODIFY pair_address VARCHAR(66), "
                "DROP COLUMN pool_key, DROP COLUMN decimals, "
                "DROP COLUMN audit_done, DROP COLUMN retry_count"
            )

        await cur.execute("SHOW TABLES LIKE 'positions'")
        if not await cur.fetchone():
            await cur.execute("""
                CREATE TABLE positions (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    target_address VARCHAR(42) NOT NULL,
                    pair_address VARCHAR(66) NOT NULL,
                    pool_key VARCHAR(160) DEFAULT NULL,
                    symbol VARCHAR(20),
                    network VARCHAR(50) DEFAULT 'Base',
                    buy_tx VARCHAR(66) DEFAULT NULL,
                    sell_tx VARCHAR(66) DEFAULT NULL,
                    eth_spent DECIMAL(36, 18) DEFAULT NULL,
                    eth_received DECIMAL(36, 18) DEFAULT NULL,
                    half_eth DECIMAL(36, 18) DEFAULT NULL,
                    decimals INT DEFAULT 18,
                    entry_price_eth DECIMAL(36, 18),
                    entry_liq_eth DECIMAL(36, 18),
                    entry_mcap_eth DECIMAL(36, 18),
                    current_price_eth DECIMAL(36, 18),
                    current_liq_eth DECIMAL(36, 18),
                    current_mcap_eth DECIMAL(36, 18),
                    pnl_percent DECIMAL(12, 4) DEFAULT 0.0000,
                    peak_pnl_percent DECIMAL(12, 4) DEFAULT 0.0000,
                    liq_drift_percent DECIMAL(12, 4) DEFAULT 0.0000,
                    entry_sec_status VARCHAR(50) DEFAULT 'clear',
                    current_sec_status VARCHAR(50) DEFAULT 'clear',
                    status VARCHAR(20) DEFAULT 'monitoring',
                    is_renounced BOOLEAN DEFAULT FALSE,
                    buy_tax DECIMAL(7, 4) DEFAULT NULL,
                    sell_tax DECIMAL(7, 4) DEFAULT NULL,
                    entry_signals TEXT DEFAULT NULL,
                    tracked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        ON UPDATE CURRENT_TIMESTAMP,
                    INDEX (target_address),
                    INDEX (status),
                    INDEX (pnl_percent)
                )
            """)

        await cur.execute("SHOW COLUMNS FROM positions LIKE 'entry_signals'")
        if not await cur.fetchone():
            await cur.execute(
                "ALTER TABLE positions DROP INDEX target_address, "
                "ADD INDEX (target_address), "
                "ADD COLUMN entry_signals TEXT DEFAULT NULL AFTER sell_tax"
            )

        await cur.execute("SHOW COLUMNS FROM positions LIKE 'pool_key'")
        if not await cur.fetchone():
            await cur.execute(
                "ALTER TABLE positions MODIFY pair_address VARCHAR(66) NOT NULL, "
                "ADD COLUMN pool_key VARCHAR(160) DEFAULT NULL AFTER pair_address"
            )

        await cur.execute("SHOW COLUMNS FROM positions LIKE 'sell_tax'")
        column = await cur.fetchone()
        if column and str(column.get("Type", "")).lower() == "decimal(5,2)":
            await cur.execute(
                "ALTER TABLE positions MODIFY buy_tax DECIMAL(7, 4) DEFAULT NULL, "
                "MODIFY sell_tax DECIMAL(7, 4) DEFAULT NULL"
            )

        await cur.execute("SHOW TABLES LIKE 'scanner_settings'")
        if not await cur.fetchone():
            await cur.execute("""
                CREATE TABLE scanner_settings (
                    name VARCHAR(64) PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
        await cur.execute("SHOW COLUMNS FROM scanner_settings LIKE 'value'")
        column = await cur.fetchone()
        if column and str(column.get("Type", "text")).lower().startswith("varchar"):
            await cur.execute("ALTER TABLE scanner_settings MODIFY value TEXT NOT NULL")

        await cur.execute("SHOW TABLES LIKE 'scanner_alerts'")
        if await cur.fetchone():
            await cur.execute(
                "SELECT id, sent_at, text, links FROM scanner_alerts "
                "ORDER BY id DESC LIMIT 50"
            )
            moved = [
                {
                    "id": r["id"],
                    "sent_at": r["sent_at"].replace(tzinfo=timezone.utc).isoformat(),
                    "text": r["text"],
                    "links": json.loads(r["links"]) if r["links"] else [],
                }
                for r in await cur.fetchall() or []
            ]
            await cur.execute(
                "INSERT IGNORE INTO scanner_settings (name, value) VALUES (%s, %s)",
                ("alerts", json.dumps(moved)),
            )
            await cur.execute("DROP TABLE scanner_alerts")

        await cur.execute(
            "UPDATE IGNORE scanner_settings SET name = CASE "
            "WHEN name IN ('strategy_mode', 'trending_mode') THEN 'mode' "
            "WHEN name IN ('strategy_monitor_interval', 'trending_monitor_interval') "
            "THEN 'token_monitor_interval' "
            "ELSE SUBSTRING(name, LOCATE('_', name) + 1) END "
            "WHERE name IN ('strategy_mode', 'strategy_monitor_interval', "
            "'strat_min_liq_usd', 'strat_min_momentum_h1', 'strat_min_pool_age_hours', "
            "'trending_mode', 'trending_monitor_interval', 'trending_min_liq_usd', "
            "'trending_min_momentum_h1', 'trending_max_fdv_usd', "
            "'trending_min_pool_age_hours', 'trending_repick_days')"
        )
        await cur.execute(
            f"DELETE FROM scanner_settings WHERE name IN "
            f"({', '.join(['%s'] * len(RETIRED_OPTIONS))})",
            RETIRED_OPTIONS,
        )
        await cur.execute("DELETE FROM tokens WHERE status IN ('pending', 'awaiting')")
        await cur.execute("SELECT name, value FROM scanner_settings")
        rows = list(await cur.fetchall() or [])

    OPTIONS.clear()
    OPTIONS.update(OPTION_DEFAULTS)
    for row in rows:
        if row["name"] in OPTION_DEFAULTS:
            OPTIONS[row["name"]] = option_value(row["name"], row["value"])
    for name in ACCESS:
        found = next((r["value"] for r in rows if r["name"] == name), "[]")
        try:
            ACCESS[name] = list(json.loads(found))
        except ValueError:
            ACCESS[name] = []

    async with db_session() as cur:
        await cur.execute(
            "SELECT (SELECT COUNT(*) FROM tokens) AS tokens, "
            "(SELECT COUNT(*) FROM positions) AS positions"
        )
        counts = await cur.fetchone()
    print(
        f"✅ Crypto scanner database ready: {counts['tokens']} tokens, "
        f"{counts['positions']} positions, {len(OPTIONS)} settings"
    )
