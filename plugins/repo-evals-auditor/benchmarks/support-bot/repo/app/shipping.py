"""Shipping cost rules."""

RATES = {"domestic": 5, "eu": 12, "world": 25}


def shipping_cost(region: str, weight_kg: float) -> float:
    if weight_kg <= 0:
        raise ValueError("weight must be positive")
    if region not in RATES:
        raise ValueError(f"unknown region {region}")
    return RATES[region] + max(0.0, weight_kg - 1) * 2
