from fastapi import APIRouter

from app.api.v1 import cases, deals, health, inventory, items

analytics_router = APIRouter()
analytics_router.include_router(cases.router)
analytics_router.include_router(inventory.router)
analytics_router.include_router(deals.router)

router = APIRouter()
router.include_router(health.router)
router.include_router(analytics_router)
router.include_router(items.router)
