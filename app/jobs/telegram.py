import asyncio
import logging
from contextlib import suppress
from decimal import Decimal, InvalidOperation

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.logging import setup_logging
from app.db.session import SessionLocal, engine
from app.domain.constants import WEAPON_CASE_TYPE
from app.models.alert import CaseAlert
from app.models.case import Case
from app.services.case_alerts import deliver_alerts, threshold_text

logger = logging.getLogger(__name__)
router = Router()
router.message.filter(F.chat.type == ChatType.PRIVATE)
MAX_ALERTS = 20
CHECK_INTERVAL_SECONDS = 60
WATCH_USAGE = (
    "Укажите номер кейса из API и условие:\n"
    "/watch 277 price 2.50 — цена $2.50 или ниже\n"
    "/watch 277 roi -45 — ROI открытия −45% или выше"
)


@router.message(Command("start", "help"))
async def help_message(message: Message) -> None:
    await message.answer(
        WATCH_USAGE
        + "\n/watches — список\n/unwatch 1 — удалить правило\n/test — проверить доставку"
    )


@router.message(Command("test"))
async def test_notification(message: Message) -> None:
    await message.answer("CSROI: тестовое уведомление доставлено.")


@router.message(Command("watch"))
async def add_watch(message: Message, command: CommandObject) -> None:
    try:
        case_id, metric, threshold = _parse_watch(command.args or "")
    except ValueError:
        await message.answer(WATCH_USAGE)
        return
    async with SessionLocal() as session:
        case = await session.get(Case, case_id)
        if case is None or case.crate_type != WEAPON_CASE_TYPE:
            await message.answer("Оружейный кейс с таким номером не найден.")
            return
        case_name = case.name
        active = await session.scalar(
            select(func.count()).select_from(CaseAlert).where(CaseAlert.chat_id == message.chat.id)
        )
        if active is not None and active >= MAX_ALERTS:
            await message.answer(f"Можно сохранить до {MAX_ALERTS} правил.")
            return
        insert_alert = (
            insert(CaseAlert)
            .values(chat_id=message.chat.id, case_id=case_id, metric=metric, threshold=threshold)
            .on_conflict_do_nothing(constraint="uq_case_alerts_rule")
            .returning(CaseAlert.id)
        )
        alert_id = await session.scalar(insert_alert)
        await session.commit()
    if alert_id is None:
        await message.answer("Такое правило уже есть.")
    else:
        await message.answer(
            f"Правило #{alert_id}: {case_name}, {threshold_text(metric, threshold)}."
        )


@router.message(Command("watches"))
async def list_watches(message: Message) -> None:
    rules = await _chat_alerts(message.chat.id)
    lines = [
        f"#{rule.id} — кейс {rule.case_id}, {threshold_text(rule.metric, rule.threshold)}"
        for rule in rules
    ]
    await message.answer("\n".join(lines) or "Активных правил пока нет.")


@router.message(Command("unwatch"))
async def remove_watch(message: Message, command: CommandObject) -> None:
    try:
        alert_id = _parse_id((command.args or "").strip())
    except ValueError:
        await message.answer("Используйте /unwatch и номер правила из /watches.")
        return
    async with SessionLocal() as session:
        stmt = (
            delete(CaseAlert)
            .where(CaseAlert.chat_id == message.chat.id, CaseAlert.id == alert_id)
            .returning(CaseAlert.id)
        )
        deleted = await session.scalar(stmt)
        await session.commit()
    await message.answer("Правило удалено." if deleted is not None else "Правило не найдено.")


async def _chat_alerts(chat_id: int) -> list[CaseAlert]:
    async with SessionLocal() as session:
        return list(
            await session.scalars(
                select(CaseAlert).where(CaseAlert.chat_id == chat_id).order_by(CaseAlert.id)
            )
        )


def _parse_watch(args: str) -> tuple[int, str, Decimal]:
    parts = args.split()
    if len(parts) != 3:
        raise ValueError
    case_id = _parse_id(parts[0])
    metric = parts[1]
    if metric not in {"price", "roi"} or len(parts[2]) > 24:
        raise ValueError
    try:
        threshold = Decimal(parts[2].replace(",", "."))
        minimum = Decimal("0.01") if metric == "price" else Decimal(-100)
        if not threshold.is_finite() or not minimum <= threshold <= Decimal("999999999999.99"):
            raise ValueError
        if threshold != threshold.quantize(Decimal("0.01")):
            raise ValueError
    except InvalidOperation as exc:
        raise ValueError from exc
    return case_id, metric, threshold


def _parse_id(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ValueError
    number = int(value)
    if not 0 < number < 2**31:
        raise ValueError
    return number


async def _check_alerts(bot: Bot) -> None:
    async def send(chat_id: int, text: str) -> bool:
        try:
            await bot.send_message(chat_id, text)
        except TelegramForbiddenError:
            # Telegram cannot deliver to a chat that has blocked the bot.
            return True
        except TelegramRetryAfter:
            raise
        except TelegramAPIError as exc:
            logger.warning("Telegram: отправка не удалась (%s).", type(exc).__name__)
            return False
        return True

    while True:
        delay = CHECK_INTERVAL_SECONDS
        try:
            await deliver_alerts(send)
        except TelegramRetryAfter as exc:
            delay = max(delay, exc.retry_after)
        except SQLAlchemyError as exc:
            logger.error("Ошибка проверки уведомлений (%s).", type(exc).__name__)
        await asyncio.sleep(delay)


async def main() -> None:
    setup_logging()
    token = settings.telegram_bot_token.get_secret_value()
    if not token:
        raise SystemExit("Укажите TELEGRAM_BOT_TOKEN в .env.")
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    async with Bot(token, session=AiohttpSession(timeout=15)) as bot:
        checker = asyncio.create_task(_check_alerts(bot))
        try:
            await dispatcher.start_polling(bot, handle_as_tasks=False, close_bot_session=False)
        finally:
            checker.cancel()
            with suppress(asyncio.CancelledError):
                await checker
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
