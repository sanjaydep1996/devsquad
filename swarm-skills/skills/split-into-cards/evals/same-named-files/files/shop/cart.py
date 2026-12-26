"""The cart: lines of (name, quantity, price)."""
from decimal import Decimal


class Cart:
    def __init__(self):
        self.lines = []

    def add(self, name, quantity, price):
        self.lines.append((name, quantity, Decimal(price)))

    def total(self):
        return sum((q * p for _, q, p in self.lines), Decimal("0.00"))
