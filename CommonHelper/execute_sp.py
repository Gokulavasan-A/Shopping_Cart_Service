from Config.data_base_config import get_db_connection, release_db_connection

def execute_command(sql: str, params: tuple | None = None) -> None:
    db_connection = None
    try:
        db_connection = get_db_connection()
        with db_connection.cursor() as cur:
            cur.execute(sql, params)
        db_connection.commit()
    except Exception:
        if db_connection:
            db_connection.rollback()
        raise
    finally:
        if db_connection:
            release_db_connection(db_connection)


def fetch_all(sql: str, params: tuple | None = None) -> list[dict]:
    db_connection = None
    try:
        db_connection = get_db_connection()
        with db_connection.cursor() as cur:
            cur.execute(sql, params)
            columns = [desc[0] for desc in cur.description]
            rows = cur.fetchall()
            return [dict(zip(columns, row)) for row in rows]
    except Exception:
        if db_connection:
            db_connection.rollback()
        raise
    finally:
        if db_connection:
            release_db_connection(db_connection)


def fetch_one(sql: str, params: tuple | None = None) -> dict:
    db_connection = None
    try:
        db_connection = get_db_connection()
        with db_connection.cursor() as cur:
            cur.execute(sql, params)
            db_connection.commit()          # commit BEFORE reading description
                                            # CALL statements write rows — must commit first
            if cur.description is None:     # CALL with no SELECT result (e.g. sp_logout)
                return {}

            columns = [desc[0] for desc in cur.description]
            row = cur.fetchone()
            return dict(zip(columns, row)) if row else {}

    except Exception:
        if db_connection:
            db_connection.rollback()
        raise
    finally:
        if db_connection:
            release_db_connection(db_connection)