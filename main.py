import subprocess
import time
from fastapi import FastAPI, HTTPException
from contextlib import asynccontextmanager
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
from models import CartItem, CartItemUpdate
from cart_service import (
    add_to_cart,
    remove_from_cart,
    update_cart_item,
    get_cart,
    clear_cart,
)

REDIS_HOST = "localhost"
REDIS_PORT = 6379
CONTAINER_NAME = "redis_queue"

redis_con = Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def ensure_redis_running():
    """
    Check if Redis is reachable. If not, attempt to start it via Docker.
    Tries in order:
      1. Redis already up → do nothing.
      2. Container exists but stopped → docker start <name>.
      3. Container doesn't exist → docker run …
    Waits up to 10 s for Redis to become reachable after a Docker action.
    Raises RuntimeError if Docker itself is not available or Redis never comes up.
    """
    # --- 1. Already reachable? ---
    try:
        redis_con.ping()
        print("✅  Redis is already running.")
        return
    except (RedisConnectionError, RedisTimeoutError):
        # Redis client couldn't reach the server — expected when it's not started yet
        pass

    print("⚠️   Redis is not reachable. Attempting to start via Docker …")

    # --- 2. Check whether the container already exists (stopped) ---
    check = subprocess.run(
        [
            "docker", "ps", "-a",
            "--filter", f"name=^{CONTAINER_NAME}$",
            "--format", "{{.Status}}",
        ],
        capture_output=True,
        text=True,
    )

    if check.returncode != 0:
        raise RuntimeError(
            "Docker CLI is not available or Docker Desktop is not running.\n"
            "Please start Docker Desktop and try again."
        )

    container_status = check.stdout.strip()

    if container_status:
        # Container exists — start it (idempotent if already running)
        print(f"🔄  Found existing container '{CONTAINER_NAME}'. Starting it …")
        subprocess.run(["docker", "start", CONTAINER_NAME], check=True)
    else:
        # Container doesn't exist — create and run it fresh
        print(f"🐳  Creating new Redis container '{CONTAINER_NAME}' …")
        subprocess.run(
            [
                "docker", "run", "-d",
                "-p", f"{REDIS_PORT}:{REDIS_PORT}",
                "--name", CONTAINER_NAME,
                "redis",
            ],
            check=True,
        )

    # --- 3. Wait for Redis to become reachable (up to 10 s) ---
    for attempt in range(10):
        time.sleep(1)
        try:
            redis_con.ping()
            print(f"✅  Redis is now reachable (after {attempt + 1}s).")
            return
        except (RedisConnectionError, RedisTimeoutError):
            print(f"   … waiting for Redis ({attempt + 1}/10)")

    raise RuntimeError(
        "Redis container was started but did not become reachable within 10 seconds."
    )

@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    ensure_redis_running()
    yield


app = FastAPI(
    title="Shopping Cart Service",
    version="1.0.0",
    description="Temporary cart management",
    lifespan=lifespan,
    root_path="/api/cart",
)

# ---------- Health check ----------
# Simple ping endpoint to verify the service is live.
# Does not touch Redis — always returns 200 if the server is up.
@app.get("/")
def index():
    return {
        "success": True,
        "message": "Shopping Cart Service is running"
    }

# ---------- Get cart for a user ----------
# GET /getallproduct/{user_id}
# Fetches all items currently in the user's cart.
# Returns an empty cart dict if the user has no items (not a 404).
@app.get("/getallproduct/{user_id}")
def fetch_cart(user_id: str):
    try:
        result = get_cart(redis_con, user_id)
        return {
            "success": True,
            "cart": result  # list/dict of cart items from Redis
        }
    except ConnectionError:
        raise HTTPException(status_code=503, detail="Redis is unavailable. Try again later.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch cart: {str(e)}")

# ---------- Add a product ----------
# POST /addproduct/{user_id}
# Accepts a CartItem body and stores it in the user's Redis cart.
@app.post("/addproduct/{user_id}")
def add_item(user_id: str, item: CartItem):
    try:
        result = add_to_cart(redis_con, user_id, item)
        return {
            "success": True,
            **result  # spreads whatever add_to_cart returns (e.g. cart contents, item count)
        }
    except ConnectionError:
        # Redis went down after startup — client should retry later
        raise HTTPException(status_code=503, detail="Redis is unavailable. Try again later.")
    except Exception as e:
        # Catch-all for unexpected errors (bad data, serialization issues, etc.)
        raise HTTPException(status_code=500, detail=f"Failed to add item: {str(e)}")

# ---------- Update quantity ----------
# PATCH /updatequantity/{user_id}/{product_id}
# Updates the quantity of an existing cart item.
# Accepts a CartItemUpdate body which contains the new quantity.
# Returns 404 if the product doesn't exist in the cart.
@app.patch("/updatequantity/{user_id}/{product_id}")
def update_item(user_id: str, product_id: str, update: CartItemUpdate):
    try:
        # Pass only the quantity field from the update model to the service
        result = update_cart_item(redis_con, user_id, product_id, update.quantity)

        # cart_service returns None when the product_id wasn't found in the cart
        if result is None:
            raise HTTPException(status_code=404, detail="Product not found in cart")

        return {
            "success": True,
            **result
        }
    except HTTPException:
        # Re-raise 404 and other intentional HTTP errors without wrapping them
        raise
    except ValueError as e:
        # Handles invalid quantity values (e.g. negative numbers) raised by cart_service
        raise HTTPException(status_code=422, detail=f"Invalid quantity: {str(e)}")
    except ConnectionError:
        raise HTTPException(status_code=503, detail="Redis is unavailable. Try again later.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update item: {str(e)}")

# ---------- Remove a product ----------
# DELETE /removeitem/{user_id}/{product_id}
# Removes a specific product from the user's cart.
# Returns 404 if the product doesn't exist in the cart.
@app.delete("/removeitem/{user_id}/{product_id}")
def remove_item(user_id: str, product_id: str):
    try:
        result = remove_from_cart(redis_con, user_id, product_id)

        # cart_service returns None when the product_id wasn't found in the cart
        if result is None:
            raise HTTPException(status_code=404, detail="Product not found in cart")

        return {
            "success": True,
            **result
        }
    except HTTPException:
        # Re-raise 404 and other intentional HTTP errors without wrapping them
        raise
    except ConnectionError:
        raise HTTPException(status_code=503, detail="Redis is unavailable. Try again later.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to remove item: {str(e)}")

# ---------- Clear cart for a user ----------
# DELETE /removecart/{user_id}
# Deletes the entire cart for a user from Redis.
# Returns 404 if the user has no cart (key doesn't exist in Redis).
@app.delete("/removecart/{user_id}")
def empty_cart(user_id: str):
    try:
        result = clear_cart(redis_con, user_id)

        # cart_service returns None when no cart key exists for this user
        if result is None:
            raise HTTPException(status_code=404, detail=f"User '{user_id}' not found")

        return {
            "success": True,
            **result
        }
    except HTTPException:
        # Re-raise 404 and other intentional HTTP errors without wrapping them
        raise
    except ConnectionError:
        raise HTTPException(status_code=503, detail="Redis is unavailable. Try again later.")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to clear cart: {str(e)}")