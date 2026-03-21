import traceback
from psycopg2 import pool, OperationalError

# ── Connection pool (initialised once at startup) ──────────────────
_pg_pool: pool.SimpleConnectionPool | None = None

# ── Creates the error_logs table if it doesn't already exist. ───────────────────────────────────────
def init_db(dsn: str) -> None:
    global _pg_pool
    try:
        _pg_pool = pool.SimpleConnectionPool(minconn=1, maxconn=10, dsn=dsn)
        _create_table()
        print("✅  PostgreSQL connection pool initialised.")
    except OperationalError as e:
        # Don't crash the app — logging is non-critical infrastructure
        print(f"⚠️   PostgreSQL unavailable at startup: {e}. Error logging will be skipped.")

# ── Creates the error_logs table if it doesn't exist. ───────────────────────────────────────
def _create_table() -> None:
    sql = """
        CREATE TABLE IF NOT EXISTS error_logs (
            id          SERIAL PRIMARY KEY,
            timestamp   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            endpoint    VARCHAR(120),
            user_id     VARCHAR(120),
            error_type  VARCHAR(120),
            error_msg   TEXT,
            stack_trace TEXT
        );
    """
    _execute(sql)

# ── Insert one error row into error_logs. ───────────────────────────────────────
def log_error(
    endpoint: str,
    error: Exception,
    user_id: str | None = None,
) -> None:
    if _pg_pool is None:
        return

    params = (
        endpoint,
        user_id,
        type(error).__name__,
        str(error),
        traceback.format_exc(),
    )

    try:
        _execute("CALL sp_log_error_entry(%s, %s, %s, %s, %s);", params)
    except Exception as log_err:
        print(f"⚠️   Failed to write error log to PostgreSQL: {log_err}")

# ── Internal helper — borrows a connection from the pool,runs the query. ───────────────────────────────────────
def _execute(sql: str, params: tuple | None = None) -> None:
    if _pg_pool is None:
        return

    conn = _pg_pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _pg_pool.putconn(conn)

# ── Closes all connections in the pool cleanly. ───────────────────────────────────────
def close_db() -> None:
    global _pg_pool
    if _pg_pool:
        _pg_pool.closeall()
        _pg_pool = None
        print("🔒  PostgreSQL connection pool closed.")