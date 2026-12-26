"""The text of the mails customers get."""


def confirmation(order):
    return f"Thank you! Your order of {order['total']} is on its way."
