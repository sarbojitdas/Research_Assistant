from fastapi import APIRouter

from src.apps.routes.router import api_router as auth_router
from src.apps.routes.v1.research_routes import router as research_router

api_router = APIRouter()

api_router.include_router(auth_router)
api_router.include_router(research_router)
