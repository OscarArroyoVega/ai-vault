"""In-memory stand-ins for the order store, payment provider and feedback table."""


class Payments:
    def refund(self, payment_id: str, amount: float) -> None:
        print("refund", payment_id, amount)


orders: dict = {}
payments = Payments()
feedback_rows: list = []
