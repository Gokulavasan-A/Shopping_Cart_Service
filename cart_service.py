import json
import uuid
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
from models import CartItem, CartItemRecord, CartSummary


def _cart_key(user_id: str) -> str:
    # Namespaces the Redis hash key per user e.g. "cart:user123"
    # Keeps all cart keys grouped and avoids collision with other Redis data
    return f"cart:{user_id}"


def _build_summary(user_id: str, raw_items: dict) -> CartSummary:
    records: list[CartItemRecord] = []

    for product_id, json_str in raw_items.items():
        try:
            data = json.loads(json_str)
        except json.JSONDecodeError:
            # Skip corrupted entries rather than crashing the entire cart fetch.
            # This can happen if Redis data was manually edited or partially written.
            continue

        # Calculate the line total for this product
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

    # Sum across all valid items
    grand_total = round(sum(r.total_Price for r in records), 2)
    total_items = sum(r.quantity for r in records)

    return CartSummary(
        user_id=user_id,
        items=records,
        total_items=total_items,
        grand_total=grand_total,
    )


def add_to_cart(redis: Redis, user_id: str, item: CartItem) -> dict:
    try:
        key = _cart_key(user_id)

        # Check if this product already exists in the user's cart hash
        existing_json = redis.hget(key, item.product_id)

        if existing_json:
            # Product exists — increment its quantity instead of creating a duplicate
            try:
                existing = json.loads(existing_json)
            except json.JSONDecodeError:
                # Stored value is corrupted — overwrite it with a fresh entry
                existing = {
                    "cart_id": str(uuid.uuid4()),
                    "product_id": item.product_id,
                    "quantity": 0,
                    "price": item.price,
                }

            existing["quantity"] += item.quantity
            redis.hset(key, item.product_id, json.dumps(existing))
            new_quantity = existing["quantity"]
            message = "Item quantity updated in cart"
        else:
            # Product is new — create a fresh cart entry with a unique cart_id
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

    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while adding to cart: {str(e)}")


def remove_from_cart(redis: Redis, user_id: str, product_id: str) -> dict | None:
    try:
        key = _cart_key(user_id)

        # hdel returns the number of fields deleted — 0 means product wasn't in the cart
        removed = redis.hdel(key, product_id)
        if removed == 0:
            return None  # Caller (route) will raise 404

        return {
            "message": "Item removed from cart",
            "product_id": product_id,
        }

    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while removing from cart: {str(e)}")


def update_cart_item(redis: Redis, user_id: str, product_id: str, quantity: int) -> dict | None:
    try:
        key = _cart_key(user_id)

        # Check if the product exists before attempting an update
        existing_json = redis.hget(key, product_id)
        if not existing_json:
            return None  # Caller (route) will raise 404

        if quantity == 0:
            # Treat quantity=0 as a remove request — no point keeping a zero-qty item
            redis.hdel(key, product_id)
            return {
                "message": "Item removed from cart (quantity set to 0)",
                "product_id": product_id,
                "quantity": 0,
            }

        try:
            existing = json.loads(existing_json)
        except json.JSONDecodeError:
            # Stored value is corrupted — raise so the caller can return a 500
            raise ValueError(f"Corrupted cart data for product '{product_id}'")

        # Update only the quantity — price and cart_id remain unchanged
        existing["quantity"] = quantity
        redis.hset(key, product_id, json.dumps(existing))

        return {
            "message": "Item quantity updated",
            "product_id": product_id,
            "quantity": quantity,
        }

    except ValueError:
        # Re-raise ValueError so the route can convert it to a 422
        raise
    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while updating cart item: {str(e)}")


def get_cart(redis: Redis, user_id: str) -> CartSummary | None:
    try:
        key = _cart_key(user_id)

        # exists() returns the number of matching keys — 0 means cart doesn't exist yet
        if not redis.exists(key):
            return None  # Caller (route) will return empty or 404

        # hgetall returns all field-value pairs in the hash as a dict
        raw = redis.hgetall(key)
        return _build_summary(user_id, raw)

    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while fetching cart: {str(e)}")


def clear_cart(redis: Redis, user_id: str) -> dict | None:
    try:
        key = _cart_key(user_id)

        # Check if the cart exists before attempting to delete
        if not redis.exists(key):
            return None  # Caller (route) will raise 404

        # delete() removes the entire hash — all products for this user are wiped
        redis.delete(key)

        return {"message": f"Cart for user '{user_id}' has been cleared"}

    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while clearing cart: {str(e)}")