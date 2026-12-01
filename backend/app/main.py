from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.models.problem import Problem

setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting {}", settings.service_name)
    yield
    logger.info("Shutting down {}", settings.service_name)


app = FastAPI(title="AI Kubernetes Agent", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def friendly_unexpected_errors(request: Request, call_next):
    """Log the stack trace on the server; send the browser a plain message.

    Registered before CORS so that this response still gets CORS headers.
    """
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled error on {} {}", request.method, request.url.path)
        problem = Problem(code="internal", title="Something went wrong",
                          message="The backend hit an unexpected error.",
                          hints=["Try again", "Check the logs: docker compose logs backend"])
        return JSONResponse(status_code=500, content={"detail": problem.model_dump()})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
