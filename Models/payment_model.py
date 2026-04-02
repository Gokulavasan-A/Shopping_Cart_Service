from pydantic import BaseModel
from typing import Optional


class PaymentOrderRequest(BaseModel):
    """Frontend sends this to create a Razorpay order before showing the payment widget."""
    order_id:    int        # our SQL order id
    amount:      float      # grand total in INR (will be converted to paise)


class PaymentOrderResponse(BaseModel):
    """Returned to frontend — passed directly to Razorpay's JS checkout widget."""
    razorpay_order_id: str
    amount_paise:      int       # amount × 100
    currency:          str
    key_id:            str       # Razorpay public key (safe to expose)
    order_id:          int       # our SQL order id — kept for reference


class PaymentVerifyRequest(BaseModel):
    """
    After the user pays, Razorpay calls our callback with these three fields.
    We verify the signature to confirm the payment is genuine.
    """
    razorpay_order_id:   str
    razorpay_payment_id: str
    razorpay_signature:  str
    order_id:            int     # our SQL order id


class PaymentVerifyResponse(BaseModel):
    success:    bool
    message:    str
    payment_id: Optional[str] = None
