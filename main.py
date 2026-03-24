from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from models import CartItem, CartItemUpdate
from config import redis_con, startup, shutdown
from error_logger import log_error
from cart_service import add_to_cart, remove_from_cart, update_cart_item, get_cart, clear_cart
from cart_snapshot import save_cart_to_sql
from fastapi.middleware.cors import CORSMiddleware

@asynccontextmanager
async def lifespan(app: FastAPI):
    startup()
    yield
    shutdown()


app = FastAPI(
    title="Shopping Cart Service",
    version="1.0.0",
    description="Temporary cart management",
    lifespan=lifespan,
    root_path="/api/cart",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # your React dev server
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health ────────────────────────────────────────────────────────────────────
@app.get("/")
def index():
    return {"success": True, "message": "Shopping Cart Service is running"}


# ── Get cart ──────────────────────────────────────────────────────────────────
@app.get("/getallproduct/{user_id}")
def fetch_cart(user_id: str):
    try:
        return {"success": True, "cart": get_cart(redis_con, user_id)}
    except ConnectionError as e:
        log_error("fetch_cart", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("fetch_cart", e, user_id=user_id)
        raise HTTPException(500, f"Failed to fetch cart: {e}")


# ── Add item ──────────────────────────────────────────────────────────────────
@app.post("/addproduct/{user_id}")
def add_item(user_id: str, item: CartItem):
    try:
        return {"success": True, **add_to_cart(redis_con, user_id, item)}
    except ConnectionError as e:
        log_error("add_item", e, user_id=user_id)
        raise HTTPException(503, "Redis is unavailable. Try again later.")
    except Exception as e:
        log_error("add_item", e, user_id=user_id)
        raise HTTPException(500, f"Failed to add item: {e}")


# ── Update quantity ───────────────────────────────────────────────────────────
@app.patch("/updatequantity/{user_id}/{product_id}")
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


# ── Remove item ───────────────────────────────────────────────────────────────
@app.delete("/removeitem/{user_id}/{product_id}")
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


# ── Clear cart ────────────────────────────────────────────────────────────────
@app.delete("/removecart/{user_id}")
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

# ── Checkout ──────────────────────────────────────────────────────────────────
@app.post("/checkout/{user_id}")
def checkout(user_id: str):
    try:
        cart = get_cart(redis_con, user_id)
        if cart is None:
            raise HTTPException(404, f"No cart found for user '{user_id}'")

        save_cart_to_sql(cart, reason="checkout")
        clear_cart(redis_con, user_id)        # wipe Redis after saving

        return {"success": True, "message": "Checkout successful", "order": cart}
    except HTTPException:
        raise
    except Exception as e:
        log_error("checkout", e, user_id=user_id)
        raise HTTPException(500, f"Checkout failed: {e}")


# ── Logout ────────────────────────────────────────────────────────────────────
@app.post("/logout/{user_id}")
def logout(user_id: str):
    try:
        cart = get_cart(redis_con, user_id)
        if cart:
            save_cart_to_sql(cart, reason="logout")  # save but keep Redis cart

        return {"success": True, "message": f"User '{user_id}' logged out"}
    except HTTPException:
        raise
    except Exception as e:
        log_error("logout", e, user_id=user_id)
        raise HTTPException(500, f"Logout failed: {e}")

