CATALOG = {
    "laptop": 65000.0,
    "headphones": 2500.0,
    "keyboard": 3200.0,
}


def lookup_item_price(item_id: str) -> float:
    """Return unit price for an item_id.

    Contains an intentional bug: raises KeyError on unknown item_id
    instead of returning HTTP 404.
    """
    return CATALOG[item_id]
