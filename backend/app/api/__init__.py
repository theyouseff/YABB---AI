from fastapi import APIRouter

from . import barcode, chat, dishes, me, meals, plan, recognize, stats, water, weight

api_router = APIRouter(prefix="/api")
api_router.include_router(me.router)
api_router.include_router(recognize.router)
api_router.include_router(barcode.router)
api_router.include_router(meals.router)
api_router.include_router(stats.router)
api_router.include_router(plan.router)
api_router.include_router(chat.router)
api_router.include_router(water.router)
api_router.include_router(weight.router)
api_router.include_router(dishes.favorites_router)
api_router.include_router(dishes.recipes_router)
