"""Model pricing (USD per 1M tokens). Pinned 2026-10-04. Update when models change."""

PRICING = {
    "gpt-4o":           {"in": 2.50,  "out": 10.00},
    "gpt-4o-mini":      {"in": 0.15,  "out": 0.60},
    "gpt-4.1":          {"in": 3.00,  "out": 12.00},
    "o4-mini":          {"in": 1.10,  "out": 4.40},
    "gpt-4o-2024-08-06": {"in": 2.50, "out": 10.00},
}


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p = PRICING.get(model)
    if p is None:
        return 0.0
    return (tokens_in / 1_000_000) * p["in"] + (tokens_out / 1_000_000) * p["out"]
