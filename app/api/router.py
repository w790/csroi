from fastapi import APIRouter

from app.api.v1 import cases, health, inventory, items

router = APIRouter()
router.include_router(health.router)
router.include_router(cases.router)
router.include_router(inventory.router)
router.include_router(items.router)
