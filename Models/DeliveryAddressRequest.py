from pydantic import BaseModel


# ── Delivery address ───────────────────────────────────────────────────────────
class DeliveryAddressRequest(BaseModel):
    order_id:     int
    user_id:      int
    full_name:    str
    phone:        str
    email:        str
    address_line: str
    city:         str
    state:        str
    pincode:      str
    payment_mode: str = "cod"