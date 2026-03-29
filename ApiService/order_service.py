import json
from CommonHelper.execute_sp import fetch_one, execute_command
from Models.order_model import (
    CheckoutRequest,
    OrderListResponse,
    OrderRecord,
    OrderStatus,
    UpdateOrderStatusRequest,
    VALID_TRANSITIONS,
)


def create_order(payload: CheckoutRequest) -> OrderRecord:
    if not payload.items:
        raise ValueError("Cart is empty — no items to checkout")

    product_ids = [item.product_id for item in payload.items]
    if len(product_ids) != len(set(product_ids)):
        raise ValueError("Duplicate product_ids found in order items")

    items = [
        {
            "product_id": item.product_id,
            "quantity":   item.quantity,
            "unit_price": float(item.unit_price),
        }
        for item in payload.items
    ]

    result = fetch_one(
        "CALL sp_create_order(%s, %s::jsonb, NULL)",
        (payload.user_id, json.dumps(items))
    )

    order_id = result.get("p_order_id")
    if not order_id:
        raise RuntimeError("Order creation returned no order_id")

    return get_order(order_id)


def get_order(order_id: int) -> OrderRecord:
    result = fetch_one(
        "SELECT fn_get_order(%s) AS order_data",
        (order_id,)
    )
    data = result.get("order_data")
    if not data:
        raise ValueError(f"Order {order_id} not found")
    return OrderRecord(**data)


def list_orders(
    user_id:   int | None = None,
    status:    OrderStatus | None = None,
    page:      int = 1,
    page_size: int = 10,
) -> OrderListResponse:
    if page < 1:
        raise ValueError("Page number must be 1 or greater")
    if not (1 <= page_size <= 100):
        raise ValueError("Page size must be between 1 and 100")

    result = fetch_one(
        "SELECT fn_list_orders(%s, %s::order_status_enum, %s, %s) AS data",
        (user_id, status.value if status else None, page, page_size)
    )

    data = result.get("data")
    if not data:
        return OrderListResponse(total=0, page=page, page_size=page_size, orders=[])

    return OrderListResponse(**data)


def update_order_status(order_id: int, payload: UpdateOrderStatusRequest) -> OrderRecord:
    order = get_order(order_id)

    allowed = VALID_TRANSITIONS.get(order.status, set())
    if payload.status not in allowed:
        raise ValueError(
            f"Cannot transition from '{order.status.value}' to '{payload.status.value}'"
        )

    execute_command(
        "CALL sp_update_order_status(%s, %s::order_status_enum)",
        (order_id, payload.status.value)
    )

    return get_order(order_id)