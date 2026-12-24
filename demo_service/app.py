from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Demo Shop Checkout API", version="1.0.0")

CATALOG = {
    "laptop": 65000.0,
    "headphones": 2500.0,
    "keyboard": 3200.0,
}

COUPONS = {
    "STUDENT10": 0.10,
    "WELCOME5": 0.05,
}


class CheckoutRequest(BaseModel):
    item_id: str
    quantity: int = 1
    split_between: int = 1
    coupon_code: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/checkout")
def checkout(payload: CheckoutRequest) -> dict[str, float | str]:
    """Calculate order total and per-person split.

    Contains an intentional edge-case bug: if split_between == 0,
    per_person_amount divides by zero instead of returning a 400 validation error
    or defaulting safely.
    """
    unit_price = CATALOG[payload.item_id]
    subtotal = unit_price * payload.quantity

    discount_rate = 0.0
    if payload.coupon_code:
        discount_rate = COUPONS.get(payload.coupon_code.upper(), 0.0)

    total = round(subtotal * (1.0 - discount_rate), 2)
    per_person = round(total / payload.split_between, 2)

    return {
        "item_id": payload.item_id,
        "total": total,
        "per_person": per_person,
    }
