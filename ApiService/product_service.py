# ApiService/product_service.py
from CommonHelper.execute_sp import fetch_all, fetch_one

_SORT_MAP = {
    "price-asc":  "p.price ASC,  p.product_id ASC",
    "price-desc": "p.price DESC, p.product_id ASC",
    "name":       "p.product_name ASC, p.product_id ASC",
    "stock":      "p.stock DESC, p.product_id ASC",
    "default":    "p.product_id ASC",
}


def get_all_products() -> list:
    """Full product list — used by legacy endpoint and cart restore."""
    return fetch_all("SELECT * FROM fn_get_all_products_in_stock()")


def get_products_paginated(
    cursor:   int | None = None,
    limit:    int        = 12,
    search:   str | None = None,
    category: str | None = None,
    sort_by:  str | None = "default",
) -> dict:
    """
    Cursor-based pagination with server-side filter + sort.

    How it works
    ────────────
    cursor = last product_id from the previous page.
    We look up that row's rank inside the filtered+sorted result set, then
    skip that many rows (offset = rank + 1). This gives stable pages even
    when rows are inserted between requests.

    Pass cursor=None for the first page.
    The response includes next_cursor (None when no more pages exist).
    """
    order_clause = _SORT_MAP.get(sort_by or "default", _SORT_MAP["default"])

    where_parts = ["p.stock > 0"]
    params: list = []

    if search:
        where_parts.append("(p.product_name ILIKE %s OR p.description ILIKE %s)")
        like = f"%{search}%"
        params += [like, like]

    if category and category.lower() != "all":
        where_parts.append("p.category = %s")
        params.append(category)

    where_sql = " AND ".join(where_parts)

    # Find offset by locating the cursor row's rank in the sorted result set
    if cursor is not None:
        rank_sql = f"""
            WITH ranked AS (
                SELECT p.product_id,
                       ROW_NUMBER() OVER (ORDER BY {order_clause}) - 1 AS rn
                FROM   items p
                WHERE  {where_sql}
            )
            SELECT rn FROM ranked WHERE product_id = %s
        """
        row    = fetch_one(rank_sql, params + [cursor])
        offset = int(row["rn"]) + 1 if row and row.get("rn") is not None else 0
    else:
        offset = 0

    # Fetch limit+1 rows so we know whether a next page exists
    fetch_sql = f"""
        SELECT p.product_id, p.product_name, p.description,
               p.price, p.stock, p.category, p.image_url
        FROM   items p
        WHERE  {where_sql}
        ORDER  BY {order_clause}
        LIMIT  %s OFFSET %s
    """
    rows = fetch_all(fetch_sql, params + [limit + 1, offset])

    has_next    = len(rows) > limit
    items       = rows[:limit]
    next_cursor = items[-1]["product_id"] if has_next and items else None

    count_row = fetch_one(f"SELECT COUNT(*) AS total FROM items p WHERE {where_sql}", params)
    total     = int(count_row["total"]) if count_row else 0

    return {
        "success":     True,
        "products":    items,
        "next_cursor": next_cursor,
        "has_next":    has_next,
        "total":       total,
        "offset":      offset,
    }


def get_distinct_categories() -> list[str]:
    rows = fetch_all(
        "SELECT DISTINCT category FROM items "
        "WHERE category IS NOT NULL AND stock > 0 ORDER BY category"
    )
    return [r["category"] for r in rows]


def reduce_stock(items: list[dict]) -> None:
    """
    Decrement stock for each item after a confirmed order.
    Uses GREATEST(stock - qty, 0) so stock never goes negative.
    items: [{ product_id, quantity }, ...]
    """
    for item in items:
        fetch_one(
            "UPDATE items SET stock = GREATEST(stock - %s, 0) "
            "WHERE product_id = %s RETURNING stock",
            (item["quantity"], item["product_id"]),
        )
