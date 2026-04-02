# ApiService/payment_service.py
# ─────────────────────────────────────────────────────────────────────────────
#  Razorpay payment gateway integration.
#
#  Razorpay is open-source friendly:
#    • Free test mode — no real money, test cards provided
#    • Open-source Python SDK: https://github.com/razorpay/razorpay-python
#    • Free sign-up: https://razorpay.com/
#
#  Flow
#  ────
#  1. Frontend calls POST /api/order/payment/create
#     → Backend creates a Razorpay order  (server-side, uses secret key)
#     → Returns { razorpay_order_id, amount_paise, currency, key_id }
#
#  2. Frontend opens Razorpay checkout widget with those values
#     → User pays (test card: 4111111111111111, any future expiry, any CVV)
#     → Razorpay calls our callback with { razorpay_order_id,
#                                          razorpay_payment_id,
#                                          razorpay_signature }
#
#  3. Frontend calls POST /api/order/payment/verify
#     → Backend verifies HMAC-SHA256 signature
#     → On success: send confirmation email + return success response
# ─────────────────────────────────────────────────────────────────────────────

import hashlib
import hmac
import logging

#import razorpay

from Config.app_config import settings
from Models.payment_model import PaymentOrderResponse, PaymentVerifyResponse

logger = logging.getLogger(__name__)


'''def _client() -> razorpay.Client:
    """Lazily create Razorpay client — fails fast if keys are missing."""
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise RuntimeError(
            "Razorpay keys not configured. "
            "Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in Config/.env."
        )
    return razorpay.Client(
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret)
    )'''


def create_payment_order(our_order_id: int, amount_inr: float) -> PaymentOrderResponse:
    """
    Create a Razorpay order.  This must happen server-side so the secret key
    is never exposed to the browser.

    Parameters
    ----------
    our_order_id : our SQL order id (kept for reference, not sent to Razorpay)
    amount_inr   : grand total in INR (converted to paise = ×100)

    Returns a PaymentOrderResponse the frontend passes directly to the
    Razorpay JS checkout widget.
    """
    client      = _client()
    amount_paise = int(round(amount_inr * 100))    # Razorpay works in paise

    rz_order = client.order.create({
        "amount":   amount_paise,
        "currency": settings.payment_currency,
        "receipt":  f"shopkart_order_{our_order_id}",
        "notes": {
            "shopkart_order_id": str(our_order_id),
        },
    })

    logger.info(
        "[Payment] Razorpay order created  rz_order=%s  our_order=%s  amount_paise=%s",
        rz_order["id"], our_order_id, amount_paise,
    )

    return PaymentOrderResponse(
        razorpay_order_id = rz_order["id"],
        amount_paise      = amount_paise,
        currency          = settings.payment_currency,
        key_id            = settings.razorpay_key_id,   # safe: this is the public key
        order_id          = our_order_id,
    )


def verify_payment_signature(
    razorpay_order_id:   str,
    razorpay_payment_id: str,
    razorpay_signature:  str,
) -> bool:
    """
    Verify Razorpay's HMAC-SHA256 signature to confirm the payment is genuine.

    Razorpay signs:  HMAC_SHA256( razorpay_order_id + "|" + razorpay_payment_id,
                                  secret_key )

    Returns True if the signature matches, False otherwise.
    Never raises — caller decides what to do on False.
    """
    try:
        body     = f"{razorpay_order_id}|{razorpay_payment_id}"
        expected = hmac.new(
            settings.razorpay_key_secret.encode("utf-8"),
            body.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        match = hmac.compare_digest(expected, razorpay_signature)
        if match:
            logger.info("[Payment] Signature valid  payment=%s", razorpay_payment_id)
        else:
            logger.warning("[Payment] Signature INVALID  payment=%s", razorpay_payment_id)
        return match
    except Exception as e:
        logger.error("[Payment] Signature check error: %s", e)
        return False
