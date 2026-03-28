from redis import Redis
from pydantic_settings import BaseSettings, SettingsConfigDict
from Config.data_base_config import init_db, close_db
from Config.redis_config import ensure_redis_running, _check_ttl_expiry
from apscheduler.schedulers.background import BackgroundScheduler


# ── Settings (auto-loaded from .env) ─────────────────────────────────────────
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="Config/.env", env_file_encoding="utf-8",case_sensitive=False)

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

# ── Lifecycle helpers ─────────
def startup() -> None:
    ensure_redis_running(redis_con,settings)
    init_db(settings.postgres_dsn)

    # Start TTL expiry background job — runs every hour
    scheduler = BackgroundScheduler()
    scheduler.add_job(lambda: _check_ttl_expiry(redis_con), "interval", hours=1)
    scheduler.start()
    print("✅  TTL expiry scheduler started.")

def shutdown() -> None:
    close_db()