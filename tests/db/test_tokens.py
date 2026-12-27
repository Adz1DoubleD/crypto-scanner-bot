import pytest

import crypto_scanner.db.tokens as tokens


@pytest.mark.asyncio
async def test_rejection_counts_empty(make_cursor, patch_session):
    cur = make_cursor(fetchall=[[]])
    patch_session(tokens, cur)
    assert await tokens.tokens_get_rejection_counts() == {}


@pytest.mark.asyncio
async def test_rejection_counts_maps_rows(make_cursor, patch_session, monkeypatch):
    cur = make_cursor(fetchall=[[{"status": "high-tax", "count": 3}]])
    patch_session(tokens, cur)
    monkeypatch.setattr(tokens, "PAIR_STATUS", ["high-tax", "unverified"])
    assert await tokens.tokens_get_rejection_counts() == {"high-tax": 3}
    assert cur.execute.call_args.args[1] == ("high-tax", "unverified")


@pytest.mark.asyncio
async def test_reset_db_truncates_both_tables(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_reset_db()
    assert [c.args[0] for c in cur.execute.call_args_list] == [
        "TRUNCATE TABLE tokens",
        "TRUNCATE TABLE positions",
    ]


@pytest.mark.asyncio
async def test_get_by_id_returns_row(make_cursor, patch_session):
    row = {"id": 8}
    cur = make_cursor(fetchone=[row])
    patch_session(tokens, cur)
    assert await tokens.tokens_get_by_id(8, "positions") == row
    assert cur.execute.call_args.args[1] == (8,)


@pytest.mark.asyncio
async def test_get_by_status_applies_lowercase_filter_and_limit(
    make_cursor, patch_session
):
    rows = [{"id": 1}]
    cur = make_cursor(fetchall=[rows])
    patch_session(tokens, cur)
    assert await tokens.tokens_get_by_status("MONITORING", "positions", 10) == rows
    assert cur.execute.call_args.args[1] == ["monitoring", 10]


@pytest.mark.asyncio
async def test_get_by_status_without_status_or_limit(make_cursor, patch_session):
    cur = make_cursor(fetchall=[[]])
    patch_session(tokens, cur)
    assert await tokens.tokens_get_by_status(None, "pairs") == []
    assert cur.execute.call_args.args[1] == []


@pytest.mark.asyncio
async def test_position_add_converts_missing_metrics_to_zero(
    make_cursor, patch_session
):
    cur = make_cursor(lastrowid=21)
    patch_session(tokens, cur)
    result = await tokens.tokens_position_add(
        {"target_address": "token", "pair_address": "pair"}, {}, "clear", True
    )
    assert result == 21
    params = cur.execute.call_args.args[1]
    assert params[1:3] == ("pair", None)
    assert params[7:13] == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert params[15:] == (True, 0.0, 0.0, None, None, "monitoring")


@pytest.mark.asyncio
async def test_position_add_passes_metrics_and_tax(make_cursor, patch_session):
    cur = make_cursor(lastrowid=6)
    patch_session(tokens, cur)
    await tokens.tokens_position_add(
        {
            "target_address": "t",
            "pair_address": "p",
            "symbol": "ABC",
            "network": "ETH",
            "buy_tx": "tx",
        },
        {"price_eth": "1.2", "liq_eth": "3", "mcap_eth": "4", "decimals": 9},
        "warning",
        False,
        {"buy_tax": "2", "sell_tax": "5"},
    )
    params = cur.execute.call_args.args[1]
    assert params == (
        "t",
        "p",
        None,
        "ABC",
        "ETH",
        "tx",
        9,
        1.2,
        3.0,
        4.0,
        1.2,
        3.0,
        4.0,
        "warning",
        "warning",
        False,
        2.0,
        5.0,
        None,
        None,
        "monitoring",
    )


@pytest.mark.asyncio
async def test_position_add_saves_what_the_pick_was_made_on(make_cursor, patch_session):
    cur = make_cursor(lastrowid=7)
    patch_session(tokens, cur)
    await tokens.tokens_position_add(
        {"target_address": "t", "pair_address": "p", "signals": {"change_h1": 5.0}},
        {},
        "clear",
        True,
    )
    assert cur.execute.call_args.args[1][-3] == '{"change_h1": 5.0}'
    assert "ON DUPLICATE KEY" not in cur.execute.call_args.args[0]


@pytest.mark.asyncio
async def test_position_update_preserves_taxes_when_gp_data_missing(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_position_update(
        {"price_eth": 1, "liq_eth": 2, "mcap_eth": 3}, 4, 5, "clear", True, 9
    )
    params = cur.execute.call_args.args[1]
    assert params == (1, 2, 3, 4, 4, 5, "clear", True, None, None, None, None, 9)


@pytest.mark.asyncio
async def test_mark_completed_updates_pair_and_position_with_pnl(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_mark_completed("token", 12.5)
    assert cur.execute.await_count == 2
    assert cur.execute.call_args.args[1] == (
        "completed",
        "completed",
        12.5,
        None,
        None,
        None,
        "token",
    )


@pytest.mark.asyncio
async def test_mark_completed_without_pnl(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_mark_completed("token")
    assert cur.execute.await_count == 2
    assert cur.execute.call_args.args[1] == (
        "completed",
        "completed",
        None,
        None,
        None,
        None,
        "token",
    )


@pytest.mark.asyncio
async def test_mark_completed_saves_sell_tx_and_real_amounts(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_mark_completed(
        "token",
        pnl=-25.0,
        sell_tx="0xsell",
        eth_spent=0.0000108,
        eth_received=0.0000081,
    )
    assert cur.execute.call_args.args[1] == (
        "completed",
        "completed",
        -25.0,
        "0xsell",
        0.0000108,
        0.0000081,
        "token",
    )


@pytest.mark.asyncio
async def test_mark_completed_keeps_stored_values_it_is_not_given(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)
    await tokens.tokens_mark_completed("token")
    sql = cur.execute.call_args.args[0]
    for column in ("pnl_percent", "sell_tx", "eth_spent", "eth_received"):
        assert f"{column} = COALESCE(%s, {column})" in sql


@pytest.mark.asyncio
async def test_pairs_record_strat_inserts_strat_row(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_checked_add("0xABC", "0xDEF", "TKN", "high-tax")

    sql = cur.execute.call_args.args[0]
    params = cur.execute.call_args.args[1]

    assert "INSERT INTO tokens" in sql
    assert "source" not in sql
    assert "audit_done" not in sql
    assert params == ("0xABC", "0xDEF", "Base", "TKN", "high-tax")


@pytest.mark.asyncio
async def test_pairs_record_strat_upserts_on_conflict(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_checked_add("0xABC", "0xDEF", "TKN", "monitoring")

    sql = cur.execute.call_args.args[0]
    assert "ON DUPLICATE KEY UPDATE" in sql
    assert "status = new.status" in sql


@pytest.mark.asyncio
async def test_a_paper_position_closes_without_touching_the_pair(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_mark_completed("token", 20.0, status="paper-closed")

    assert cur.execute.await_count == 1
    assert cur.execute.call_args.args[1][0] == "paper-closed"


@pytest.mark.asyncio
async def test_closing_keeps_watch_picks_apart_and_stamps_the_time(
    make_cursor, patch_session
):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_mark_completed("token")

    query = cur.execute.call_args.args[0]
    assert (
        "status = IF(status = 'paper', "
        "IF(%s = 'removed', 'paper-removed', 'paper-closed'), %s)" in query
    )
    assert "last_updated = NOW()" in query
    assert "AND status IN ('monitoring', 'paper')" in query


@pytest.mark.asyncio
async def test_removing_leaves_the_token_alone(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_mark_completed("token", status="removed")

    assert cur.execute.await_count == 1
    assert cur.execute.call_args.args[1][:2] == ("removed", "removed")


@pytest.mark.asyncio
async def test_a_token_checked_again_moves_to_now(make_cursor, patch_session):
    cur = make_cursor()
    patch_session(tokens, cur)

    await tokens.tokens_checked_add("0xa", "0xp", "A", "whale")

    assert "found_at = NOW()" in cur.execute.call_args.args[0]


@pytest.mark.asyncio
async def test_positions_list_filters_by_status_and_days(make_cursor, patch_session):
    cur = patch_session(tokens, make_cursor(fetchall=[[{"id": 1}]]))

    assert await tokens.positions_list(("completed", "paper-closed"), days=7) == [
        {"id": 1}
    ]

    sql, args = cur.execute.call_args.args
    assert "IN (%s,%s)" in sql
    assert "INTERVAL %s DAY" in sql
    assert args == ("completed", "paper-closed", 7, 500)


@pytest.mark.asyncio
async def test_positions_list_for_all_time_has_no_window(make_cursor, patch_session):
    cur = patch_session(tokens, make_cursor())

    assert await tokens.positions_list(("monitoring",)) == []

    sql, args = cur.execute.call_args.args
    assert "INTERVAL" not in sql
    assert args == ("monitoring", 500)


@pytest.mark.asyncio
async def test_pairs_list_filters(make_cursor, patch_session):
    cur = patch_session(tokens, make_cursor())

    await tokens.tokens_list(("pending", "awaiting"), limit=5)
    sql, args = cur.execute.call_args.args
    assert "WHERE status IN (%s,%s)" in sql and "source" not in sql
    assert args == ("pending", "awaiting", 5)

    await tokens.tokens_list()
    sql, args = cur.execute.call_args.args
    assert "WHERE" not in sql
    assert args == (200,)


@pytest.mark.asyncio
async def test_stats_are_one_flat_set(make_cursor, patch_session):
    cur = patch_session(
        tokens,
        make_cursor(
            fetchall=[
                [{"checked": 2, "rejected": 2}],
                [
                    {
                        "bought": 2,
                        "closed": 1,
                        "avg_pnl": -30,
                        "wins": 0,
                        "eth_pnl": 0.001,
                        "eth_counted": 2,
                        "would_closed": 0,
                        "would_avg": None,
                        "would_wins": None,
                        "picks": 1,
                        "active": 1,
                        "watch_open": 3,
                    }
                ],
            ],
        ),
    )

    stats, *_ = await tokens.tokens_get_stats(days=7)

    assert (stats["checked"], stats["picks"], stats["avg_pnl"]) == (2, 1, -30.0)
    assert (stats["active_positions"], stats["watch_open"]) == (1, 3)
    assert stats["would_avg"] == 0.0 and "monitors" not in stats
    sql = " ".join(c.args[0] for c in cur.execute.call_args_list)
    assert "source" not in sql and "GROUP BY monitor" not in sql
