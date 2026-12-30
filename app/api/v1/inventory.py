from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.config import settings
from app.schemas.inventory import InventoryOut, SteamInventory
from app.services.inventory import assess_inventory

router = APIRouter(prefix="/inventory", tags=["inventory"])
MAX_UPLOAD_BYTES = 32 * 1024 * 1024


@router.post("", status_code=201)
async def create_snapshot(
    payload: SteamInventory, session: AsyncSession = Depends(get_session)
) -> InventoryOut:
    result = await assess_inventory(payload, session, settings.skinport_currency)
    await session.commit()
    return result


@router.post("/upload", status_code=201, summary="Оценить инвентарь из JSON-файла Steam")
async def upload_inventory(
    file: UploadFile, session: AsyncSession = Depends(get_session)
) -> InventoryOut:
    """Выберите полный JSON инвентаря CS2 в UTF-8 размером до 32 МиБ."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Размер файла превышает 32 МиБ.")
    try:
        payload = SteamInventory.model_validate_json(data.removeprefix(b"\xef\xbb\xbf"))
    except ValidationError as exc:
        errors = exc.errors(include_input=False, include_context=False, include_url=False)
        raise HTTPException(status_code=422, detail=errors) from exc
    return await create_snapshot(payload, session)
