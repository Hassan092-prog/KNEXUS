from contextlib import asynccontextmanager
import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.errors import (
    APIProblem,
    error_response,
    handle_api_problem,
    handle_http_error,
    handle_unexpected_error,
    handle_validation_error,
)
from app.api.v1.router import api_router
from app.core.auth import CSRF_HEADER_NAME, CSRF_HEADER_VALUE
from app.core.config import settings
from app.core.database import engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("knexus")

_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing KNEXUS Backend...")
    yield
    logger.info("Shutting down KNEXUS Backend...")
    await engine.dispose()


app = FastAPI(
    title=settings.APP_NAME,
    description="Enterprise Knowledge Network for Exploration and Unified Services API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def csrf_protection(request: Request, call_next):
    if (
        settings.AUTH_MODE == "session"
        and request.method.upper() in _STATE_CHANGING_METHODS
    ):
        login_path = f"{settings.API_V1_PREFIX}/auth/login"
        if request.url.path.rstrip("/") != login_path:
            if request.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE:
                return error_response(
                    request,
                    403,
                    "CSRF_REQUIRED",
                    "Missing or invalid CSRF protection header.",
                )
    return await call_next(request)


@app.middleware("http")
async def request_correlation_id(request: Request, call_next):
    request_id = uuid4()
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(request_id)
    return response


if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            CSRF_HEADER_NAME,
        ],
        expose_headers=["X-Request-ID"],
    )


app.add_exception_handler(APIProblem, handle_api_problem)
app.add_exception_handler(RequestValidationError, handle_validation_error)
app.add_exception_handler(StarletteHTTPException, handle_http_error)
app.add_exception_handler(Exception, handle_unexpected_error)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Welcome to the KNEXUS API",
        "docs": "/docs",
        "health": f"{settings.API_V1_PREFIX}/health",
    }
