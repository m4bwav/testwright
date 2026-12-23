"""What an order costs to send. Money in cents."""

FREE_FROM = 5000
PARCEL = 495


def shipping(subtotal, express=False):
    """Orders of 50.00 or more ship free, others cost 4.95. Express adds 6.00 to both."""
    cost = 0 if subtotal >= FREE_FROM else PARCEL
    return cost + (600 if express else 0)
