"""Aerodrome Slipstream (concentrated liquidity) pools: quotes and swaps. Each
Slipstream factory has its own router; the newest is quoted by pool address
through Aerodrome's Metaquoter, the original by tick spacing."""

from typing import Any

from web3 import AsyncWeb3, Web3

SLIP_POOL_ABI = [
    {
        "name": "factory",
        "type": "function",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    },
    {
        "name": "tickSpacing",
        "type": "function",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "int24"}],
    },
    {
        "name": "token0",
        "type": "function",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    },
    {
        "name": "slot0",
        "type": "function",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [
            {"name": "sqrtPriceX96", "type": "uint160"},
            {"name": "tick", "type": "int24"},
            {"name": "observationIndex", "type": "uint16"},
            {"name": "observationCardinality", "type": "uint16"},
            {"name": "observationCardinalityNext", "type": "uint16"},
            {"name": "unlocked", "type": "bool"},
        ],
    },
]

SLIP_ROUTER_ABI = [
    {
        "name": "exactInputSingle",
        "type": "function",
        "stateMutability": "payable",
        "inputs": [
            {
                "name": "params",
                "type": "tuple",
                "components": [
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "tickSpacing", "type": "int24"},
                    {"name": "recipient", "type": "address"},
                    {"name": "deadline", "type": "uint256"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "amountOutMinimum", "type": "uint256"},
                    {"name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
            }
        ],
        "outputs": [{"name": "amountOut", "type": "uint256"}],
    },
    {
        "name": "multicall",
        "type": "function",
        "stateMutability": "payable",
        "inputs": [{"name": "data", "type": "bytes[]"}],
        "outputs": [{"name": "results", "type": "bytes[]"}],
    },
    {
        "name": "unwrapWETH9",
        "type": "function",
        "stateMutability": "payable",
        "inputs": [
            {"name": "amountMinimum", "type": "uint256"},
            {"name": "recipient", "type": "address"},
        ],
        "outputs": [],
    },
]

SLIP_QUOTER_ABI = [
    {
        "name": "quoteExactInputSingle",
        "type": "function",
        "stateMutability": "nonpayable",
        "inputs": [
            {
                "name": "params",
                "type": "tuple",
                "components": [
                    {"name": "tokenIn", "type": "address"},
                    {"name": "tokenOut", "type": "address"},
                    {"name": "amountIn", "type": "uint256"},
                    {"name": "tickSpacing", "type": "int24"},
                    {"name": "sqrtPriceLimitX96", "type": "uint160"},
                ],
            }
        ],
        "outputs": [
            {"name": "amountOut", "type": "uint256"},
            {"name": "sqrtPriceX96After", "type": "uint160"},
            {"name": "initializedTicksCrossed", "type": "uint32"},
            {"name": "gasEstimate", "type": "uint256"},
        ],
    },
    {
        "name": "quoteExactInputSingleV3",
        "type": "function",
        "stateMutability": "nonpayable",
        "inputs": [
            {"name": "pool", "type": "address"},
            {"name": "tokenIn", "type": "address"},
            {"name": "amountIn", "type": "uint256"},
            {"name": "sqrtPriceLimitX96", "type": "uint160"},
        ],
        "outputs": [
            {"name": "amountOut", "type": "uint256"},
            {"name": "sqrtPriceX96After", "type": "uint160"},
            {"name": "initializedTicksCrossed", "type": "uint32"},
        ],
    },
]


async def slip_quote(
    w3: AsyncWeb3, slip: dict[str, Any], token_in: str, token_out: str, amount: int
) -> int:
    """What swapping amount of token_in for token_out in the pool returns now."""
    quoter = w3.eth.contract(
        address=Web3.to_checksum_address(slip["quoter"]), abi=SLIP_QUOTER_ABI
    )
    if slip["by_pool"]:
        call = quoter.functions.quoteExactInputSingleV3(
            slip["pool"], token_in, amount, 0
        )
    else:
        call = quoter.functions.quoteExactInputSingle(
            (token_in, token_out, amount, slip["tick_spacing"], 0)
        )
    return (await call.call())[0]


def slip_swap(
    w3: AsyncWeb3,
    slip: dict[str, Any],
    token_in: str,
    token_out: str,
    recipient: str,
    amount: int,
    min_out: int,
    deadline: int,
    unwrap: bool = False,
) -> Any:
    """The router call that swaps amount of token_in for token_out. With
    unwrap, the WETH that comes out reaches the recipient as ETH."""
    router = w3.eth.contract(
        address=Web3.to_checksum_address(slip["router"]), abi=SLIP_ROUTER_ABI
    )
    params = (
        token_in,
        token_out,
        slip["tick_spacing"],
        router.address if unwrap else recipient,
        deadline,
        amount,
        min_out,
        0,
    )
    if not unwrap:
        return router.functions.exactInputSingle(params)
    return router.functions.multicall(
        [
            router.encode_abi("exactInputSingle", args=[params]),
            router.encode_abi("unwrapWETH9", args=[min_out, recipient]),
        ]
    )
