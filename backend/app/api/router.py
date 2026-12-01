from fastapi import APIRouter

from app.api import clusters, health, investigate

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(clusters.router)
api_router.include_router(investigate.router)
