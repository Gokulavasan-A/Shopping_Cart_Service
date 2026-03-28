from fastapi import APIRouter,HTTPException
from ApiService.product_service import get_all_products

router = APIRouter()

@router.get("/getallproducts")
def get_products_list():
    try:
        products = get_all_products()
        return {"success": True, "products": products}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch products: {e}")