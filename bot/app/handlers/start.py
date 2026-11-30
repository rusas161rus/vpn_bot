"""Команды /start, /help, /id и показ главного меню."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, User

from app.config import Settings
from app.modules.access import has_subscription
from app.modules.database import Database
from app.modules.keyboards import BTN_TELEGRAM_ID, main_menu
from app.modules.messages import (
    ACCESS_PENDING_TEXT,
    HELP_TEXT,
    MENU_HINT,
    TELEGRAM_ID_TEMPLATE,
    WEB_LOGIN_DISABLED_TEXT,
    WEB_LOGIN_FAIL_TEXT,
    WEB_LOGIN_OK_TEXT,
)
from app.modules.remnawave import RemnawaveClient
from app.modules.webapi import WebApiClient, parse_web_login

router = Router(name="start")


async def _intro(
    telegram_id: int,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> tuple[str, ReplyKeyboardMarkup]:
    """Текст приветствия и меню по факту наличия подписки."""

    access = await has_subscription(telegram_id, settings, remnawave)
    if access is False:
        return ACCESS_PENDING_TEXT, main_menu(full=False)
    return MENU_HINT, main_menu()


@router.message(CommandStart())
async def start_handler(
    message: Message,
    command: CommandObject,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
    webapi: WebApiClient,
) -> None:
    """Показать меню и обновить профиль пользователя в БД.

    Отдельная ветка — вход в кабинет: `/start web_<token>`. Тогда меню
    не показываем: человек пришёл из браузера за подтверждением.
    """

    user = message.from_user
    if user is None:
        return

    # Любая команда выхода прерывает незавершённый ввод.
    await db.clear_pending_input(user.id)
    await db.register_user(
        user.id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        language_code=user.language_code,
    )

    web_login_token = parse_web_login(command.args)
    if web_login_token is not None:
        await _confirm_web_login(message, user, web_login_token, webapi)
        return

    text, markup = await _intro(user.id, settings, remnawave)
    await message.answer(text, reply_markup=markup)


async def _confirm_web_login(
    message: Message,
    user: User,
    token: str,
    webapi: WebApiClient,
) -> None:
    """Передать вебу подтверждение входа и ответить пользователю."""

    if not webapi.enabled:
        await message.answer(WEB_LOGIN_DISABLED_TEXT, parse_mode="HTML")
        return

    confirmed = await webapi.confirm_web_login(token, user.id, user.username)
    # Тексты содержат <b>, без parse_mode теги придут пользователю как текст.
    await message.answer(
        WEB_LOGIN_OK_TEXT if confirmed else WEB_LOGIN_FAIL_TEXT,
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def help_handler(
    message: Message,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Краткая справка по кнопкам."""

    if message.from_user is None:
        return

    access = await has_subscription(message.from_user.id, settings, remnawave)
    if access is False:
        await message.answer(
            ACCESS_PENDING_TEXT,
            reply_markup=main_menu(full=False),
        )
        return

    await message.answer(
        HELP_TEXT,
        reply_markup=main_menu(),
        parse_mode="HTML",
    )


@router.message(Command("id"))
@router.message(F.text == BTN_TELEGRAM_ID)
async def telegram_id_handler(message: Message) -> None:
    """Показать Telegram ID пользователя."""

    if message.from_user is None:
        return

    await message.answer(
        TELEGRAM_ID_TEMPLATE.format(telegram_id=message.from_user.id),
        parse_mode="HTML",
    )
