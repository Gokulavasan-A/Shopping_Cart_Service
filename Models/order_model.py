import enum
from pydantic import BaseModel, field_validator
from typing import Optional
from datetime import datetime


class OrderStatus(str, enum.Enum):
    PENDING    = "pending"
    CONFIRMED  = "confirmed"
    PROCESSING = "processing"
    SHIPPED    = "shipped"
    DELIVERED  = "delivered"
    CANCELLED  = "cancelled"


VALID_TRANSITIONS = {
    OrderStatus.PENDING:    {OrderStatus.CONFIRMED,  OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED:  {OrderStatus.PROCESSING, OrderStatus.CANCELLED},
    OrderStatus.PROCESSING: {OrderStatus.SHIPPED,    OrderStatus.CANCELLED},
    OrderStatus.SHIPPED:    {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED:  set(),
    OrderStatus.CANCELLED:  set(),
}


class CartItemIn(BaseModel):
    product_id: int
    quantity:   int
    unit_price: float

    @field_validator("quantity")
    @classmethod
    def quantity_must_be_positive(cls, v):
        if v <= 0:
            raise ValueError("Quantity must be greater than 0")
        return v

    @field_validator("unit_price")
    @classmethod
    def price_must_be_positive(cls, v):
        if v <= 0:
            raise ValueError("Price must be greater than 0")
        return v


class CheckoutRequest(BaseModel):
    user_id: int
    items:   list[CartItemIn]


class UpdateOrderStatusRequest(BaseModel):
    status: OrderStatus


class OrderItemRecord(BaseModel):
    order_item_id: int
    order_id:      Optional[int] = None
    product_id:    int
    quantity:      int
    unit_price:    float
    total_price:   float


class OrderRecord(BaseModel):
    order_id:    int
    user_id:     int
    total_price: float
    status:      OrderStatus
    created_at:  datetime
    updated_at:  Optional[datetime] = None
    items:       list[OrderItemRecord] = []


class OrderListResponse(BaseModel):
    total:     int
    page:      int
    page_size: int
    orders:    list[OrderRecord]