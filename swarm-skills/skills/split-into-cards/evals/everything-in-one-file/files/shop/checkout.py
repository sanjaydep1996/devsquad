"""Turns a cart into an order."""
from shop.mail import confirmation


def place_order(cart, email, send):
    order = {"email": email, "total": cart.total(), "lines": list(cart.lines)}
    send(email, confirmation(order))
    return order
