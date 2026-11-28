from fastapi import APIRouter

from . import chat, me, meals, plan, recognize, stats

api_router = APIRouter(prefix="/api")
api_router.include_router(me.router)
api_router.include_router(recognize.router)
api_router.include_router(meals.router)
api_router.include_router(stats.router)
api_router.include_router(plan.router)
api_router.include_router(chat.router)
