# ApiController/product_api_controller.py
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query

from ApiService.product_service import (
    get_all_products,
    get_products_paginated,
    get_distinct_categories,
)
from Logger.error_logger import log_error

router = APIRouter()

SortBy = Literal["default", "price-asc", "price-desc", "name", "stock"]


@router.get("/getallproducts")
def get_products_list():
    """Legacy full list — used by cart restore and internal services."""
    try:
        products = get_all_products()
        return {"success": True, "products": products}
    except Exception as e:
        log_error("getallproducts", e)
        raise HTTPException(500, f"Failed to fetch products: {e}")


@router.get("/getproducts")
def get_products(
    cursor:   Optional[int] = Query(None,      description="Last seen product_id (omit for page 1)"),
    limit:    int           = Query(12, ge=1, le=100, description="Page size"),
    search:   Optional[str] = Query(None,      description="Search product name + description"),
    category: Optional[str] = Query(None,      description="Filter by category"),
    sort_by:  SortBy = Query("default", description="default|price-asc|price-desc|name|stock"),
):
    """
    Cursor-based paginated products with server-side filter + sort.

    First page : omit cursor (or pass cursor=null)
    Next pages : pass next_cursor from previous response

    Resetting to page 1: simply omit cursor — do this whenever search/category/sort changes.
    """
    try:
        return get_products_paginated(
            cursor=cursor, limit=limit,
            search=search, category=category, sort_by=sort_by,
        )
    except Exception as e:
        log_error("getproducts", e)
        raise HTTPException(500, f"Failed to fetch products: {e}")


@router.get("/getcategories")
def get_categories():
    """Return distinct non-null categories for the filter bar."""
    try:
        return {"success": True, "categories": get_distinct_categories()}
    except Exception as e:
        log_error("getcategories", e)
        raise HTTPException(500, f"Failed to fetch categories: {e}")
