from typing import Optional
from fastapi import APIRouter, HTTPException, Query, status
from ApiService.order_service import (
    create_order, get_order, list_orders, update_order_status,
)
from Models.order_model import (
    CheckoutRequest, OrderListResponse, OrderRecord,
    OrderStatus, UpdateOrderStatusRequest,
)
from Logger.error_logger import log_error

router = APIRouter()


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
    user_id:   Optional[int] = Query(None, description="Filter by user id"),
    status:    Optional[OrderStatus] = Query(None, description="Filter by status"),
    page:      int = Query(1,  ge=1,        description="Page number"),
    page_size: int = Query(10, ge=1, le=100, description="Items per page"),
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