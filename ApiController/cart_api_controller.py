from fastapi import APIRouter,HTTPException
from ApiService.cart_service import get_cart, add_to_cart, update_cart_item, remove_from_cart, clear_cart, save_on_logout, save_on_checkout
from Config.app_config import redis_con
from Logger.error_logger import log_error
from Models.cart_model import CartItem, CartItemUpdate

router = APIRouter()

# ── Get cart items ─────────────────────────────────────────────────────────────────────────────────
@router.get("/getcartitems/{user_id}")
def fetch_cart(user_id: str):
    try:
        return {"success": True, "cart": get_cart(redis_con, user_id)}
    except ConnectionError as e:
        log_error("fetch_cart", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("fetch_cart", e, user_id=user_id)
        raise HTTPException(500, f"Failed to fetch cart: {e}")



# ── Method to add product to the cart ─────────────────────────────────────────────────────────────────────────────────
@router.post("/additems/{user_id}")
def add_item(user_id: str, item: CartItem):
    try:
        return {"success": True, **add_to_cart(redis_con, user_id, item)}
    except ConnectionError as e:
        log_error("add_item", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("add_item", e, user_id=user_id)
        raise HTTPException(500, f"Failed to add item: {e}")


# ── Method to update quantity of an item ──────────────────────────────────────────────────────────────────────────
@router.patch("/updatequantity/{user_id}/{product_id}")
def update_item(user_id: str, product_id: str, update: CartItemUpdate):
    try:
        result = update_cart_item(redis_con, user_id, product_id, update.quantity)
        if result is None:
            raise HTTPException(404, "Product not found in cart")
        return {"success": True, **result}
    except HTTPException:
        raise
    except ValueError as e:
        log_error("update_item", e, user_id=user_id)
        raise HTTPException(422, f"Invalid quantity: {e}")
    except ConnectionError as e:
        log_error("update_item", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("update_item", e, user_id=user_id)
        raise HTTPException(500, f"Failed to update item: {e}")


# ── Method to remove cart item ──────────────────────────────────────────────────────────────────────────────
@router.delete("/removeitem/{user_id}/{product_id}")
def remove_item(user_id: str, product_id: str):
    try:
        result = remove_from_cart(redis_con, user_id, product_id)
        if result is None:
            raise HTTPException(404, "Product not found in cart")
        return {"success": True, **result}
    except HTTPException:
        raise
    except ConnectionError as e:
        log_error("remove_item", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("remove_item", e, user_id=user_id)
        raise HTTPException(500, f"Failed to remove item: {e}")


# ── Method to clear cart items ───────────────────────────────────────────────────────────────────────────────
@router.delete("/removecart/{user_id}")
def empty_cart(user_id: str):
    try:
        result = clear_cart(redis_con, user_id)
        if result is None:
            raise HTTPException(404, f"User '{user_id}' not found")
        return {"success": True, **result}
    except HTTPException:
        raise
    except ConnectionError as e:
        log_error("empty_cart", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("empty_cart", e, user_id=user_id)
        raise HTTPException(500, f"Failed to clear cart: {e}")


# ── Method to checkout the cart ─────────────────────────────────────────────────────────────────────────────────
@router.post("/checkout/{user_id}")
def checkout(user_id: str):
    """
    Full checkout flow handled inside save_on_checkout():
      1. Read Redis cart
      2. Sync all items to SQL atomically  (one SP call, one transaction)
      3. Mark cart checked_out + return full order data
      4. Clear Redis after SQL confirmed
    """
    try:
        order = save_on_checkout(redis_con, user_id)
        return {
            "success": True,
            "message": "Checkout successful",
            "order": order  # pass directly to payment / order service
        }
    except ValueError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        log_error("checkout", e, user_id=user_id)
        raise HTTPException(500, f"Checkout failed: {e}")


# ── Logout ────────────────────────────────────────────────────
@router.post("/logout/{user_id}")
def logout(user_id: str):
    """
    Full logout flow handled inside save_on_logout():
      1. Read Redis cart
      2. Sync to SQL if items exist       (one SP call, one transaction)
      3. Log logout event in cart_history
      Redis cart is preserved — user resumes on next login.
    """
    try:
        save_on_logout(redis_con, user_id)
        return {"success": True, "message": f"User '{user_id}' logged out"}
    except Exception as e:
        log_error("logout", e, user_id=user_id)
        raise HTTPException(500, f"Logout failed: {e}")