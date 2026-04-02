# ApiController/order_api_controller.py
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import JSONResponse
from ApiService.order_service import (
    create_order, get_order, list_orders, update_order_status,
)
from ApiService.otp_service import (
    generate_and_send_otp, verify_otp, get_otp_status, OTPError,
)
from ApiService.email_service import get_delivery_contact, send_order_confirmation
from ApiService.cart_service import clear_cart
from Models.DeliveryAddressRequest import DeliveryAddressRequest
from Models.order_model import (
    CheckoutRequest, OrderListResponse, OrderRecord,
    OrderStatus, UpdateOrderStatusRequest,
)
from Models.otp_model import OtpSendRequest, OtpVerifyRequest
from CommonHelper.execute_sp import fetch_one, execute_command, fetch_all
from Config.app_config import redis_con, settings
from Logger.error_logger import log_error

router = APIRouter()


# ── Orders ─────────────────────────────────────────────────────────────────────
@router.post("/checkout", response_model=OrderRecord, status_code=status.HTTP_201_CREATED)
def checkout(payload: CheckoutRequest):
    try:
        return create_order(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log_error("checkout", e, user_id=payload.user_id)
        raise HTTPException(500, f"Order creation failed: {e}")


@router.get("/getorder/{order_id}", response_model=OrderRecord)
def fetch_order(order_id: int):
    try:
        return get_order(order_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        log_error("fetch_order", e)
        raise HTTPException(500, f"Failed to fetch order: {e}")


@router.get("/getorders", response_model=OrderListResponse)
def fetch_orders(
    user_id:   Optional[int]         = Query(None),
    status:    Optional[OrderStatus] = Query(None),
    page:      int                   = Query(1,  ge=1),
    page_size: int                   = Query(10, ge=1, le=100),
):
    try:
        return list_orders(user_id=user_id, status=status, page=page, page_size=page_size)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log_error("fetch_orders", e)
        raise HTTPException(500, f"Failed to fetch orders: {e}")


@router.patch("/updatestatus/{order_id}", response_model=OrderRecord)
def change_status(order_id: int, payload: UpdateOrderStatusRequest):
    try:
        return update_order_status(order_id, payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        log_error("change_status", e)
        raise HTTPException(500, f"Failed to update status: {e}")



@router.post("/saveaddress")
def save_address(payload: DeliveryAddressRequest):
    """Save delivery address after OTP verified. Upserts — safe to call twice."""
    try:
        execute_command(
            "CALL sp_save_delivery_address(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (payload.order_id, payload.user_id, payload.full_name, payload.phone,
             payload.email, payload.address_line, payload.city, payload.state,
             payload.pincode, payload.payment_mode)
        )
        return {"success": True, "message": "Delivery address saved"}
    except Exception as e:
        log_error("save_address", e)
        raise HTTPException(500, f"Failed to save address: {e}")


# ── OTP ────────────────────────────────────────────────────────────────────────
@router.post("/otp/generate")
def otp_generate(payload: OtpSendRequest):
    """
    Generate + send OTP via TextBelt SMS (open-source, self-hostable).
    Free key="textbelt" = 1 SMS/day. Paid/self-hosted for production.
    https://github.com/typpo/textbelt
    """
    try:
        result = generate_and_send_otp(
            order_id  = payload.order_id,
            raw_phone = payload.phone,
        )
        # Persist send event to otp_log (best-effort)
        try:
            execute_command(
                "CALL sp_log_otp(%s, NULL, %s, %s, NULL)",
                (payload.order_id, result["sent_to"], result.get("msg_id") or "")
            )
        except Exception as log_err:
            log_error("otp_generate_log", log_err)

        return {
            "success":            True,
            "message":            f"OTP sent to {result['sent_to']}",
            "sent_to":            result["sent_to"],
            "resend_after_secs":  result["resend_after_secs"],
            "expires_in_secs":    result["expires_in_secs"],
            "attempts_remaining": result["attempts_remaining"],
            "delivery_mode":      result.get("delivery_mode", "sms"),
            "debug_otp":          result.get("debug_otp"),
        }
    except OTPError as e:
        raise HTTPException(429, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except RuntimeError as e:
        log_error("otp_generate", e)
        raise HTTPException(503, str(e))
    except Exception as e:
        log_error("otp_generate", e)
        raise HTTPException(500, f"OTP generation failed: {e}")


@router.post("/otp/verify")
def otp_verify(payload: OtpVerifyRequest):
    """
    Verify OTP.
    On success: marks DB row verified, confirms order status, sends email.
    Error codes: WRONG_OTP | EXPIRED | LOCKED | NOT_FOUND | ALREADY_VERIFIED
    """
    try:
        verify_otp(payload.order_id, payload.otp)

        # Mark verified in DB
        try:
            execute_command("CALL sp_mark_otp_verified(%s)", (payload.order_id,))
        except Exception as e:
            log_error("otp_verify_db", e)

        # Advance order status: pending → confirmed
        try:
            execute_command(
                "CALL sp_update_order_status(%s, %s::order_status_enum)",
                (payload.order_id, "confirmed")
            )
        except Exception as e:
            log_error("otp_verify_status", e)

        # Send confirmation email (non-fatal) — recipient from delivery_addresses after saveaddress
        try:
            order = get_order(payload.order_id)
            to_email, cust_name = get_delivery_contact(payload.order_id)
            recipient = (to_email or settings.smtp_from or "").strip()
            send_order_confirmation(
                to_email      = recipient,
                customer_name = (cust_name or f"Customer #{order.user_id}").strip(),
                order_id      = payload.order_id,
                items         = [{"product_id":i.product_id,"quantity":i.quantity,
                                   "unit_price":float(i.unit_price),"total_price":float(i.total_price)}
                                  for i in order.items],
                grand_total   = float(order.total_price),
            )
        except Exception as e:
            log_error("otp_verify_email", e)

        # Clear Redis cart — resolve user_id from DB so email/get_order failure cannot break this.
        try:
            row = fetch_one(
                "SELECT user_id FROM public.orders WHERE order_id = %s",
                (payload.order_id,),
            )
            uid = row.get("user_id") if row else None
            if uid is not None:
                clear_cart(redis_con, int(uid))
        except Exception as e:
            log_error("otp_verify_clear_cart", e)

        return {"success": True, "message": "OTP verified — order confirmed"}

    except OTPError as e:
        if e.code in ("EXPIRED", "LOCKED"):
            try:
                execute_command(
                    "CALL sp_mark_otp_terminal(%s, %s::otp_status_enum, NULL)",
                    (payload.order_id, e.code.lower())
                )
            except Exception:
                pass
        # Wrong OTP is an expected case — return 200 so fetch/axios does not treat it as a hard failure.
        if e.code == "WRONG_OTP":
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "success": False,
                    "code":    e.code,
                    "message": str(e),
                },
            )
        otp_status = {
            "NOT_FOUND":         status.HTTP_404_NOT_FOUND,
            "EXPIRED":           status.HTTP_410_GONE,
            "ALREADY_VERIFIED":  status.HTTP_409_CONFLICT,
            "LOCKED":            status.HTTP_429_TOO_MANY_REQUESTS,
        }
        http_status = otp_status.get(e.code, status.HTTP_400_BAD_REQUEST)
        raise HTTPException(
            http_status,
            detail={"success": False, "message": str(e), "code": e.code},
        )
    except Exception as e:
        log_error("otp_verify", e)
        raise HTTPException(500, f"OTP verification failed: {e}")


@router.get("/otp/status/{order_id}")
def otp_status(order_id: int):
    """Countdown timers for OTP panel — never returns the OTP value."""
    s = get_otp_status(order_id)
    if not s:
        raise HTTPException(404, "No active OTP for this order")
    return {"success": True, **s}


# ── Status master ──────────────────────────────────────────────────────────────
@router.get("/statuses")
def get_statuses(
    category: Optional[str] = Query(None, description="Filter by: order | cart | otp")
):
    """
    Returns status_master rows for the frontend.
    Use this to render status labels, colours, and sort order without
    hard-coding strings in the frontend.
    """
    try:
        if category:
            rows = fetch_all(
                "SELECT status_id, status_code, display_label, sort_order, is_terminal "
                "FROM public.status_master WHERE category = %s ORDER BY sort_order",
                (category,)
            )
        else:
            rows = fetch_all(
                "SELECT status_id, category, status_code, display_label, sort_order, is_terminal "
                "FROM public.status_master ORDER BY category, sort_order"
            )
        return {"success": True, "statuses": rows}
    except Exception as e:
        log_error("get_statuses", e)
        raise HTTPException(500, f"Failed to fetch statuses: {e}")