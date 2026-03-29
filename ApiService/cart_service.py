import json
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
from CommonHelper.execute_sp import execute_command, fetch_one
from Models.cart_model import CartItem, CartItemRecord, CartSummary

# ─────────────────────────────────────────────────────────────
#  INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────
def _cart_key(user_id: str) -> str:
    # Namespaces the Redis hash key per user e.g. "cart:user123"
    # Keeps all cart keys grouped and avoids collision with other Redis data
    return f"cart:{user_id}"


def _build_summary(user_id: int, raw_items: dict) -> CartSummary:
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
                cart_id=data.get("cart_id", 0),
                user_id=user_id,
                product_id=int(product_id),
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

def _cart_summary_to_json(cart: CartSummary) -> str:
    """
    Convert CartSummary.items to a JSONB array string for sp_sync_redis_cart.
    Single call per event — NOT one call per item.
    """
    items = [
        {
            "product_id":  int(item.product_id),
            "quantity":    item.quantity,
            "unit_price":  item.price,
            "total_price": item.total_Price,
        }
        for item in cart.items
    ]
    return json.dumps(items)

# ─────────────────────────────────────────────────────────────
#  REDIS OPERATIONS
# ─────────────────────────────────────────────────────────────

def get_cart(redis: Redis, user_id: int) -> CartSummary | None:
    try:
        key = _cart_key(str(user_id))

        if redis.exists(key):
            raw = redis.hgetall(key)
            return _build_summary(user_id, raw)

        return restore_cart_from_db(redis, user_id)

    except (RedisConnectionError, RedisTimeoutError) as e:
        raise ConnectionError(f"Redis is unavailable: {str(e)}")
    except Exception as e:
        raise RuntimeError(f"Unexpected error while fetching cart: {str(e)}")

def restore_cart_from_db(redis: Redis, user_id: int) -> CartSummary | None:
    """
    Called when Redis has no cart key for the user.
    Reads the active cart from SQL and re-hydrates Redis
    so all subsequent operations work normally.
    """
    result = fetch_one(
        "SELECT fn_get_active_cart(%s) AS cart",
        (user_id,)
    )

    cart_json = result.get("cart")
    if not cart_json:
        return None                        # no active cart in DB either

    # cart_json is already a dict (psycopg2 parses jsonb automatically)
    items = cart_json.get("items", [])
    if not items:
        return None

    # Re-hydrate Redis hash so future add/update/remove work normally
    key = f"cart:{user_id}"
    for item in items:
        field = str(item["product_id"])
        entry = {
            "product_id": item["product_id"],
            "quantity":   item["quantity"],
            "price":      float(item["unit_price"]),
        }
        redis.hset(key, field, json.dumps(entry))

    # Now read back through normal path to build CartSummary
    raw = redis.hgetall(key)
    return _build_summary(user_id, raw)

def add_to_cart(redis: Redis, user_id: int, item: CartItem) -> dict:
    try:
        key = _cart_key(str(user_id))
        field = str(item.product_id)

        # Check if this product already exists in the user's cart hash
        existing_json = redis.hget(key, field)

        if existing_json:
            # Product exists — increment its quantity instead of creating a duplicate
            try:
                existing = json.loads(existing_json)
            except json.JSONDecodeError:
                # Stored value is corrupted — overwrite it with a fresh entry
                existing = {
                    "product_id": item.product_id,
                    "quantity": 0,
                    "price": item.price,
                }

            existing["quantity"] += item.quantity
            redis.hset(key, field, json.dumps(existing))
            new_quantity = existing["quantity"]
            message = "Item quantity updated in cart"
        else:
            # Product is new — create a fresh cart entry with a unique cart_id
            entry = {
                "product_id": item.product_id,
                "quantity": item.quantity,
                "price": item.price,
            }
            redis.hset(key, field, json.dumps(entry))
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


def update_cart_item(redis: Redis, user_id: int, product_id: int, quantity: int) -> dict | None:
    try:
        key = _cart_key(str(user_id))
        field = str(product_id)

        # Check if the product exists before attempting an update
        existing_json = redis.hget(key, field)
        if not existing_json:
            return None  # Caller (route) will raise 404

        if quantity == 0:
            # Treat quantity=0 as a remove request — no point keeping a zero-qty item
            redis.hdel(key, field)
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
        redis.hset(key, field, json.dumps(existing))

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


def remove_from_cart(redis: Redis, user_id: int, product_id: int) -> dict | None:
    try:
        key = _cart_key(str(user_id))
        field = str(product_id)

        # hdel returns the number of fields deleted — 0 means product wasn't in the cart
        removed = redis.hdel(key, field)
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


def clear_cart(redis: Redis, user_id: int) -> dict | None:
    try:
        key = _cart_key(str(user_id))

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


# ─────────────────────────────────────────────────────────────
#  REDIS -> SQL SYNC  (core)
# ─────────────────────────────────────────────────────────────

def sync_cart_to_sql(cart: CartSummary, reason: str) -> int | None:
    """
    Persist the ENTIRE Redis cart to SQL in ONE stored procedure call.

    Problems this solves vs the old per-item loop approach:
      Old: N SP calls for N items -> N DB round trips
      New: 1 SP call regardless of item count -> 1 round trip

      Old: No transaction — item 3 of 5 could fail, leaving partial rows
      New: All upserts happen inside one PG transaction — all-or-nothing

      Old: SP looked up cart_id on every item call (N extra SELECTs)
      New: SP resolves cart_id once at the top, uses it for all items

      Old: cart_history got one row per item — N rows of noise per event
      New: cart_history gets exactly one row per event with full snapshot

      Old: Deleted items in Redis were never removed from cart_details
      New: SP diffs and deletes items not in the incoming payload

    Returns the SQL cart_id so the caller can pass it directly to
    sp_checkout_cart without a second lookup.
    """
    if not cart or not cart.items:
        return None

    result = fetch_one(
        "CALL sp_sync_redis_cart(%s, %s::jsonb, %s, %s, %s, NULL)",
        (
            int(cart.user_id),
            _cart_summary_to_json(cart),
            reason,
            cart.grand_total,
            cart.total_items,
        )
    )
    return result.get("p_cart_id")


# ─────────────────────────────────────────────────────────────
#  SCENARIO-SPECIFIC SAVE FUNCTIONS
#  Each one wraps sync_cart_to_sql with the correct reason label
#  and handles any extra steps specific to that scenario.
# ─────────────────────────────────────────────────────────────

def save_on_checkout(redis: Redis, user_id: int) -> dict:
    """
    Checkout scenario:
      1. Read Redis cart — raise if empty
      2. Sync all items to SQL atomically     (reason='checkout')
         SP returns cart_id — no second lookup needed
      3. Mark cart_header 'checked_out'
         + return full order payload
      4. Clear Redis ONLY after SQL confirmed

    Safety: if step 3 fails, cart_header stays 'active'.
            if step 4 fails (Redis down), SQL is still correct.
            Redis will be cleaned on the next TTL scheduler run.
    """
    cart = get_cart(redis, user_id)
    if not cart or not cart.items:
        raise ValueError(f"No active cart for user '{user_id}'")

    # Sync Redis -> SQL, receive cart_id back
    cart_id = sync_cart_to_sql(cart, reason="checkout")
    if not cart_id:
        raise RuntimeError("SQL sync returned no cart_id — checkout aborted")

    # Mark checked_out + fetch full order data (cart_id passed directly)
    result = fetch_one(
        "CALL sp_checkout_cart(%s, %s, NULL)",
        (int(user_id), cart_id)
    )
    order = result.get("p_result")

    # Wipe Redis only after SQL is committed
    clear_cart(redis, user_id)

    return order


def save_on_logout(redis: Redis, user_id: int) -> None:
    """
    Logout scenario:
      1. Read Redis cart
      2. Sync to SQL if cart has items        (reason='logout')
      3. Log logout event in cart_history
      4. Redis cart is KEPT — user resumes on next login

    Cart stays 'active' in SQL. Items are safely persisted.
    Empty cart users still get a logout_saved history entry.
    """
    try:
        cart = get_cart(redis, user_id)

        if cart and cart.items:
            sync_cart_to_sql(cart, reason="logout")

        # Log logout event regardless of whether cart had items
        execute_command("CALL sp_logout(%s)", (int(user_id),))
    except Exception as e:
        raise RuntimeError(f"Unexpected error while adding to cart: {str(e)}")

def save_on_ttl_expiry(redis: Redis, user_id: int) -> None:
    """
    Redis TTL expiry scenario (called by _check_ttl_expiry scheduler):
      1. Read Redis cart BEFORE the key is deleted
      2. Sync to SQL if cart has items        (reason='ttl_expiry')
      3. Caller deletes the Redis key after this returns

    Reading BEFORE delete prevents the race condition where
    the Redis key disappears while we're trying to read it.
    SQL cart_header status is updated separately by sp_expire_carts.
    """
    cart = get_cart(redis, user_id)
    if cart and cart.items:
        sync_cart_to_sql(cart, reason="ttl_expiry")


def save_on_abandoned(redis: Redis, user_id: int) -> None:
    """
    Abandoned cart scenario (called by scheduler before sp_mark_abandoned_carts):
      Sync latest Redis state to SQL first so the DB snapshot
      reflects actual items at the moment of abandonment.
      SQL SP then marks status='abandoned' and logs it.
    """
    cart = get_cart(redis, user_id)
    if cart and cart.items:
        sync_cart_to_sql(cart, reason="abandoned")