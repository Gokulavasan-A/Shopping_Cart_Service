from redis import Redis
from pydantic_settings import BaseSettings, SettingsConfigDict
from Config.data_base_config import init_db, close_db
from Config.redis_config import ensure_redis_running, _check_ttl_expiry
from apscheduler.schedulers.background import BackgroundScheduler


# ── Settings (auto-loaded from .env) ─────────────────────────────────────────
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="Config/.env", env_file_encoding="utf-8",case_sensitive=False)

    # Redis
    redis_host: str
    redis_port: int
    redis_container_name: str

    # Postgres
    postgres_dsn: str

    # SMS — TextBelt
    textbelt_api_key: str = "textbelt"
    textbelt_base_url: str = "https://textbelt.com"

    # Email — SMTP
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_use_tls: bool = False
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "noreply@shopkart.local"

    # Payment — Razorpay
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    payment_currency: str = "INR"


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

    if settings.textbelt_api_key == "textbelt":
        print("⚠️   TextBelt using free tier (1 OTP SMS/day).")
    else:
        print("✅  TextBelt SMS configured.")

    # Start TTL expiry background job — runs every hour
    scheduler = BackgroundScheduler()
    scheduler.add_job(lambda: _check_ttl_expiry(redis_con), "interval", hours=1)
    scheduler.start()
    print("✅  TTL expiry scheduler started.")

def shutdown() -> None:
    close_db()