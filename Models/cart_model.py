from pydantic import BaseModel, Field


class CartItem(BaseModel):
    product_id: int
    quantity: int
    price: float

class CartItemUpdate(BaseModel):
    quantity: int


class CartItemRecord(BaseModel):
    cart_id: int
    user_id: int
    product_id: int
    quantity: int
    price: float
    total_Price: float


class CartSummary(BaseModel):
    user_id: int
    items: list[CartItemRecord]
    total_items: int
    grand_total: float