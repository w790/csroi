from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import settings
from app.schemas.inventory import InventoryOut, SteamInventory
from app.services.inventory import assess_inventory

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.post("", status_code=201)
async def create_snapshot(
    payload: SteamInventory, session: AsyncSession = Depends(get_session)
) -> InventoryOut:
    result = await assess_inventory(payload, session, settings.skinport_currency)
    await session.commit()
    return result
