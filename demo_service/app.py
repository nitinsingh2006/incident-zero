from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from demo_service.pricing import CATALOG, lookup_item_price

app = FastAPI(title="Demo Shop Checkout API", version="1.0.0")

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
    per_person_amount divides by zero instead of returning a 400 validation error.
    """
    if payload.split_between <= 0:
        raise HTTPException(status_code=400, detail="split_between must be >= 1")
    unit_price = lookup_item_price(payload.item_id)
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
