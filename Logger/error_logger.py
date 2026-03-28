import traceback
from CommonHelper.execute_sp import execute_command

# ── Insert one error row into error_logs. ───────────────────────────────────────────────────────
def log_error(endpoint: str,error: Exception,user_id: int | None = None,) -> None:
    params = (
        endpoint,
        str(user_id),
        type(error).__name__,
        str(error),
        traceback.format_exc(),
    )
    try:
        execute_command("CALL sp_log_error_entry(%s, %s, %s, %s, %s);", params)
    except Exception as log_err:
        print(f"⚠️   Failed to write error log to Postgres SQL: {log_err}")