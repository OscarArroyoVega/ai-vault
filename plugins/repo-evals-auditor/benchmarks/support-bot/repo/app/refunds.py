"""Refund rules and payment call."""
from datetime import date

from app.db import orders, payments


def calculate_refund(order: dict, today: date) -> float:
    days = (today - order["delivered_on"]).days
    if days <= 30:
        return order["total"]
    if days <= 60:
        return order["total"] * 0.5
    return 0.0


def issue_refund(order_id: str, amount: float) -> str:
    order = orders.get(order_id)
    payments.refund(order["payment_id"], amount)
    order["refunded"] = True
    return f"Refunded {amount}"
