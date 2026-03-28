from psycopg2 import pool, OperationalError

# ── Connection pool (initialised once at startup) ──────────────────────────────────────────────
db_connection_pool: pool.SimpleConnectionPool | None = None

# ── Method create the DateBase connection pool ─────────────────────────────────────────────────
def init_db(dsn: str) -> None:
    global db_connection_pool
    try:
        db_connection_pool = pool.SimpleConnectionPool(minconn=1, maxconn=10, dsn=dsn)
        print("✅  Postgres SQL connection pool initialised.")
    except OperationalError as e:
        print(f"⚠️   Postgres SQL unavailable at startup: {e}. Error logging will be skipped.")

#── Method to get DataBase Connection ────────────────────────────────────────────────────────────
def get_db_connection():
    if db_connection_pool is None:
        raise Exception("Pool not initialized")
    return db_connection_pool.getconn()

#── Method to release DataBase Connection ────────────────────────────────────────────────────────────
def release_db_connection(connection):
    if db_connection_pool:
        db_connection_pool.putconn(connection)

# ── Closes all connections in the pool cleanly. ──────────────────────────────────────────────────
def close_db() -> None:
    global db_connection_pool
    if db_connection_pool:
        db_connection_pool.closeall()
        db_connection_pool = None
        print("🔒  Postgres SQL connection pool closed.")
