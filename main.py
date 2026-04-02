from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

from ApiController import cart_api_controller, product_api_controller, order_api_controller
from Config.app_config import startup, shutdown

#import logging

#logging.basicConfig(level=logging.INFO)
@asynccontextmanager
async def lifespan(app: FastAPI):
    startup()
    yield
    shutdown()


app = FastAPI(
    title="Shopping Cart Service",
    version="1.0.0",
    description="Temporary cart management",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(cart_api_controller.router, prefix="/api/cart")
app.include_router(product_api_controller.router, prefix="/api/product")
app.include_router(order_api_controller.router, prefix="/api/order")


@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Consistent JSON for Pydantic/query validation failures (422)."""
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "message": "Request validation failed",
            "detail": exc.errors(),
        },
    )