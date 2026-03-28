from pydantic import BaseModel, Field


class CartItem(BaseModel):
    product_id: str
    quantity: int
    price: float

class CartItemUpdate(BaseModel):
    quantity: int


class CartItemRecord(BaseModel):
    cart_id: str
    user_id: str
    product_id: str
    quantity: int
    price: float
    total_Price: float


class CartSummary(BaseModel):
    user_id: str
    items: list[CartItemRecord]
    total_items: int
    grand_total: float