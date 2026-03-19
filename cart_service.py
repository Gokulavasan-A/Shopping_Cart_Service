import json
import uuid
from redis import Redis
from models import CartItem, CartItemRecord, CartSummary


def _cart_key(user_id: str) -> str:
    return f"cart:{user_id}"


def _build_summary(user_id: str, raw_items: dict) -> CartSummary:
    records: list[CartItemRecord] = []
    for product_id, json_str in raw_items.items():
        data = json.loads(json_str)
        total_price = round(data["quantity"] * data["price"], 2)
        records.append(
            CartItemRecord(
                cart_id=data["cart_id"],
                user_id=user_id,
                product_id=product_id,
                quantity=data["quantity"],
                price=data["price"],
                total_Price=total_price,
            )
        )
    grand_total = round(sum(r.total_Price for r in records), 2)
    total_items = sum(r.quantity for r in records)
    return CartSummary(
        user_id=user_id,
        items=records,
        total_items=total_items,
        grand_total=grand_total,
    )



def add_to_cart(redis: Redis, user_id: str, item: CartItem) -> dict:
    key = _cart_key(user_id)
    existing_json = redis.hget(key, item.product_id)

    if existing_json:
        existing = json.loads(existing_json)
        existing["quantity"] += item.quantity
        redis.hset(key, item.product_id, json.dumps(existing))
        new_quantity = existing["quantity"]
        message = "Item quantity updated in cart"
    else:
        entry = {
            "cart_id": str(uuid.uuid4()),
            "product_id": item.product_id,
            "quantity": item.quantity,
            "price": item.price,
        }
        redis.hset(key, item.product_id, json.dumps(entry))
        new_quantity = item.quantity
        message = "Item added to cart"

    return {
        "message": message,
        "product_id": item.product_id,
        "quantity": new_quantity,
    }


def remove_from_cart(redis: Redis, user_id: str, product_id: str) -> dict | None:
    key = _cart_key(user_id)
    removed = redis.hdel(key, product_id)
    if removed == 0:
        return None
    return {
        "message": "Item removed from cart",
        "product_id": product_id,
    }


def update_cart_item(redis: Redis, user_id: str, product_id: str, quantity: int) -> dict | None:
    key = _cart_key(user_id)
    existing_json = redis.hget(key, product_id)

    if not existing_json:
        return None

    if quantity == 0:
        redis.hdel(key, product_id)
    else:
        existing = json.loads(existing_json)
        existing["quantity"] = quantity
        redis.hset(key, product_id, json.dumps(existing))

    return {
            "message": "Item removed from cart",
            "product_id": product_id,
            "quantity": 0,
        }


def get_cart(redis: Redis, user_id: str) -> CartSummary|None:
    key = _cart_key(user_id)
    if not redis.exists(key):
        return None
    raw = redis.hgetall(key)
    return _build_summary(user_id, raw)


def clear_cart(redis: Redis, user_id: str) -> dict|None:
    key = _cart_key(user_id)
    if not redis.exists(key):
        return None
    redis.delete(key)
    return {"message": f"Cart for user '{user_id}' has been cleared"}