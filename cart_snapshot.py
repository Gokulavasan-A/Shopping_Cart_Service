from error_logger import _execute


# ── Save entire cart to SQL ────────────────────────────────────────────────────
def save_cart_to_sql(cart_summary, reason: str) -> None:
    """
    Persists all items from a CartSummary into cart_snapshot table.
    reason: 'checkout' | 'logout' | 'ttl_expiry'
    """
    if cart_summary is None:
        return

    for item in cart_summary.items:
        params = (
            item.user_id,
            item.product_id,
            item.cart_id,
            item.quantity,
            item.price,
            item.total_Price,
            reason,
        )
        _execute("CALL sp_save_cart_snapshot(%s, %s, %s, %s, %s, %s, %s);", params)