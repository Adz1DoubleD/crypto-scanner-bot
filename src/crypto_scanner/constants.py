"""Pair statuses, their labels and the stats periods."""

PAIR_LABELS = {
    "low-liquidity": "Low Liquidity",
    "no-data": "No Data",
    "high-tax": "High Tax",
    "unverified": "Unverified",
    "honey-pot": "Honeypot",
    "risky-owner": "Risky Owner",
    "owner-controls": "Owner Controls",
    "sell-unchecked": "Couldn't Check",
    "metrics-rejected": "Metrics",
    "whale": "Big Holder",
    "unknown-hook": "Unknown Hook",
}

PAIR_STATUS = list(PAIR_LABELS)
STATUS_LABELS = {
    "watched": "Would Buy",
    "monitoring": "Bought",
    "completed": "Completed",
    **PAIR_LABELS,
}
STATS_PERIODS = {1: "24h", 7: "7 Days", 30: "30 Days", 0: "All Time"}
