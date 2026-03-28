#from Config.app_config import settings, redis_con
from ApiService.cart_service import save_on_ttl_expiry
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
import subprocess
import time

TTL_SECONDS = 86400  # 1 day

# ── Redis bootstrap ────────────────────────────────────────────────────────────────
def ensure_redis_running(redis_con, settings) -> None:
    try:
        redis_con.ping()
        print("✅  Redis is already running.")
        return
    except (RedisConnectionError, RedisTimeoutError):
        pass

    print("⚠️   Redis not reachable — attempting Docker start …")

    check = subprocess.run(
        ["docker", "ps", "-a",
         "--filter", f"name=^{settings.redis_container_name}$",
         "--format", "{{.Status}}"],
        capture_output=True, text=True,
    )
    if check.returncode != 0:
        raise RuntimeError("Docker CLI unavailable. Start Docker Desktop and try again.")

    if check.stdout.strip():
        print(f"🔄  Starting existing container '{settings.redis_container_name}' …")
        subprocess.run(["docker", "start", settings.redis_container_name], check=True)
    else:
        print(f"🐳  Creating new Redis container '{settings.redis_container_name}' …")
        subprocess.run(
            ["docker", "run", "-d",
             "-p", f"{settings.redis_port}:{settings.redis_port}",
             "--name", settings.redis_container_name, "redis"],
            check=True,
        )

    for attempt in range(10):
        time.sleep(1)
        try:
            redis_con.ping()
            print(f"✅  Redis reachable after {attempt + 1}s.")
            return
        except (RedisConnectionError, RedisTimeoutError):
            print(f"   … waiting ({attempt + 1}/10)")

    raise RuntimeError("Redis did not become reachable within 10 seconds.")


# ── Scheduler job: save + clear Redis carts near TTL expiry ──────────────────
def _check_ttl_expiry(redis_con) -> None:
    """
    Runs every hour via APScheduler.

    For each 'cart:*' key in Redis:
      - No TTL set  -> assign TTL_SECONDS (prevents keys living forever)
      - TTL expired -> sync to SQL first, THEN delete Redis key

    Order matters: save_on_ttl_expiry reads the key BEFORE it is deleted.
    If we deleted first, the data would be gone before SQL could save it.
    """

    keys = redis_con.keys("cart:*")
    for key in keys:
        ttl = redis_con.ttl(key)
        if ttl == -1:
            # No TTL assigned yet — set one
            redis_con.expire(key, TTL_SECONDS)
        elif ttl <= 0:
            # Key expired — sync to SQL before deleting
            user_id = key.split(":", 1)[1]
            try:
                save_on_ttl_expiry(redis_con, user_id)
            except Exception as e:
                print(f"⚠️   TTL expiry sync failed for user {user_id}: {e}")
            finally:
                # Always delete even if SQL sync failed — stale key should not stay
                redis_con.delete(key)
