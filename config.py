import subprocess
import time
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, TimeoutError as RedisTimeoutError
from pydantic_settings import BaseSettings, SettingsConfigDict
from error_logger import init_db, close_db
from apscheduler.schedulers.background import BackgroundScheduler
from cart_snapshot import save_cart_to_sql
from cart_service import get_cart, clear_cart

TTL_SECONDS = 86400  # 1 day

# ── Settings (auto-loaded from .env) ─────────────────────────────────────────
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    redis_host: str
    redis_port: int
    redis_container_name: str
    postgres_dsn: str


settings = Settings()  # single instance used everywhere


# ── Shared Redis client ────────────────────────────
redis_con = Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    decode_responses=True,
)


# ── Redis bootstrap ────────────────────────────────
def ensure_redis_running() -> None:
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

def _check_ttl_expiry() -> None:
    """
    Scans all cart:* keys in Redis, saves and removes carts
    that are about to expire within the next check interval.
    """
    keys = redis_con.keys("cart:*")
    for key in keys:
        ttl = redis_con.ttl(key)
        if ttl == -1:
            # No TTL set yet — assign one
            redis_con.expire(key, TTL_SECONDS)
        elif ttl <= 0:
            # Already expired or about to — save and clear
            user_id = key.split(":", 1)[1]
            cart = get_cart(redis_con, user_id)
            if cart:
                save_cart_to_sql(cart, reason="ttl_expiry")
            redis_con.delete(key)

# ── Lifecycle helpers ─────────
def startup() -> None:
    ensure_redis_running()
    init_db(settings.postgres_dsn)

    # Start TTL expiry background job — runs every hour
    scheduler = BackgroundScheduler()
    scheduler.add_job(_check_ttl_expiry, "interval", hours=1)
    scheduler.start()
    print("✅  TTL expiry scheduler started.")

def shutdown() -> None:
    close_db()