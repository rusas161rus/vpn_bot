"""«Мои устройства»: список, примечания, удаление одного и всех."""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.config import Settings
from app.modules import messages
from app.modules.access import for_feature, load_users, resolve_subscription
from app.modules.database import Database
from app.modules.devices import (
    DEVICES_PAGE_SIZE,
    device_limit,
    device_name,
    find_device,
    format_device_list,
)
from app.modules.keyboards import (
    BTN_DEVICES,
    confirm_action,
    devices_keyboard,
    subscription_picker,
)
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import title
from app.modules.ui import edit_message, message_of

router = Router(name="devices")


async def build_list(
    db: Database,
    remnawave: RemnawaveClient,
    telegram_id: int,
    user_id: int,
    subscription_title: str,
    *,
    page: int = 0,
    limit: int | None = None,
) -> tuple[str, InlineKeyboardMarkup] | None:
    """Текст страницы и клавиатура; None, если панель недоступна."""

    try:
        devices = await remnawave.devices(user_id)
    except RemnawaveError:
        return None

    notes = await db.device_notes(telegram_id, user_id)
    text = format_device_list(
        subscription_title,
        devices,
        notes,
        page=page,
        limit=limit,
    )
    return text, devices_keyboard(devices, user_id, page=page)


def _parse_three(data: str) -> tuple[int, int, str] | None:
    """'dd:123:0:abcdefgh' → (123, 0, 'abcdefgh')."""

    parts = data.split(":")
    if len(parts) != 4:
        return None
    try:
        return int(parts[1]), int(parts[2]), parts[3]
    except ValueError:
        return None


@router.message(Command("devices"))
@router.message(F.text == BTN_DEVICES)
async def devices_menu(
    message: Message,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Показать устройства или предложить выбрать подписку."""

    if message.chat.type != "private":
        await message.answer(messages.PRIVATE_ONLY_TEXT)
        return
    if message.from_user is None:
        return

    # Переход в раздел прерывает начатый ввод примечания.
    await db.clear_pending_input(message.from_user.id)

    users = await load_users(message.from_user.id, remnawave)
    if users is None:
        await message.answer(messages.REMNAWAVE_UNAVAILABLE_TEXT)
        return
    if not users:
        await message.answer(messages.ACCESS_DENIED_TEXT)
        return

    allowed = for_feature(
        users,
        telegram_id=message.from_user.id,
        settings=settings,
    )
    if not allowed:
        await message.answer(messages.NO_ACTIVE_TEXT)
        return

    if len(allowed) == 1:
        user = allowed[0]
        built = await build_list(
            db,
            remnawave,
            message.from_user.id,
            int(user["id"]),
            title(user),
            limit=device_limit(user),
        )
        if built is None:
            await message.answer(messages.REMNAWAVE_UNAVAILABLE_TEXT)
            return
        text, markup = built
        await message.answer(text, parse_mode="HTML", reply_markup=markup)
        return

    await message.answer(
        messages.PICK_DEVICE_SUBSCRIPTION_TEXT,
        reply_markup=subscription_picker(allowed, prefix="dev"),
    )


@router.callback_query(F.data.startswith("dev:"))
async def devices_for_subscription(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Список устройств выбранной подписки."""

    if callback.data is None:
        return
    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    built = await build_list(
        db,
        remnawave,
        callback.from_user.id,
        user_id,
        title(selected),
        limit=device_limit(selected),
    )
    if built is None:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    await edit_message(callback, built[0], built[1])
    await callback.answer()


@router.callback_query(F.data.startswith("dref:"))
async def refresh_devices(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Обновить список по кнопке, оставаясь на той же странице."""

    if callback.data is None:
        return
    parts = callback.data.split(":")
    try:
        user_id = int(parts[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return
    page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0

    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    built = await build_list(
        db,
        remnawave,
        callback.from_user.id,
        user_id,
        title(selected),
        page=page,
        limit=device_limit(selected),
    )
    if built is None:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    await edit_message(callback, built[0], built[1])
    await callback.answer("Обновлено")


@router.callback_query(F.data.startswith("dpage:"))
async def change_page(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Перейти на другую страницу списка устройств."""

    if callback.data is None:
        return
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    try:
        user_id = int(parts[1])
    except ValueError:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    built = await build_list(
        db,
        remnawave,
        callback.from_user.id,
        user_id,
        title(selected),
        page=int(parts[2]),
        limit=device_limit(selected),
    )
    if built is None:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    await edit_message(callback, built[0], built[1])
    await callback.answer()


@router.callback_query(F.data.startswith("dn:"))
async def start_note(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Спросить примечание к устройству."""

    if callback.data is None:
        return
    parsed = _parse_three(callback.data)
    if parsed is None:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    user_id, index, prefix = parsed
    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    try:
        devices = await remnawave.devices(user_id)
    except RemnawaveError:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    device = find_device(devices, index, prefix)
    if device is None:
        await callback.answer(messages.STALE_LIST_TEXT, show_alert=True)
        return

    hwid = str(device.get("hwid") or "")
    await db.set_pending_input(
        callback.from_user.id,
        "device_note",
        {
            "user_id": user_id,
            "hwid": hwid,
            "subscription": title(selected),
            "page": index // DEVICES_PAGE_SIZE,
            "limit": device_limit(selected),
        },
    )

    message = message_of(callback)
    if message is not None:
        await message.answer(
            messages.NOTE_PROMPT.format(name=html.escape(device_name(device))),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dd:"))
async def ask_delete_device(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Создать одноразовый токен и показать подтверждение."""

    if callback.data is None:
        return
    parsed = _parse_three(callback.data)
    if parsed is None:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    user_id, index, prefix = parsed
    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    try:
        devices = await remnawave.devices(user_id)
    except RemnawaveError:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    device = find_device(devices, index, prefix)
    if device is None:
        await callback.answer(messages.STALE_LIST_TEXT, show_alert=True)
        return

    hwid = str(device.get("hwid") or "")
    token = await db.create_action(
        callback.from_user.id,
        "delete_device",
        {
            "user_id": user_id,
            "hwid": hwid,
            "title": title(selected),
            "page": index // DEVICES_PAGE_SIZE,
        },
    )

    message = message_of(callback)
    if message is not None:
        os_version = str(device.get("osVersion") or "").strip() or "—"
        await message.answer(
            messages.DELETE_DEVICE_CONFIRM.format(
                title=html.escape(title(selected)),
                name=html.escape(device_name(device)),
                os=html.escape(os_version),
                hwid=html.escape(hwid),
            ),
            parse_mode="HTML",
            reply_markup=confirm_action("delete_device", token),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dall:"))
async def ask_delete_all(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Подтверждение удаления всех устройств."""

    if callback.data is None:
        return
    try:
        user_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    try:
        devices = await remnawave.devices(user_id)
    except RemnawaveError:
        await callback.answer(
            messages.REMNAWAVE_UNAVAILABLE_TEXT,
            show_alert=True,
        )
        return

    token = await db.create_action(
        callback.from_user.id,
        "delete_all_devices",
        {"user_id": user_id, "title": title(selected)},
    )

    message = message_of(callback)
    if message is not None:
        await message.answer(
            messages.DELETE_ALL_CONFIRM.format(
                title=html.escape(title(selected)),
                count=len(devices),
            ),
            parse_mode="HTML",
            reply_markup=confirm_action("delete_all_devices", token),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dc:"))
async def confirm_delete_action(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
    remnawave: RemnawaveClient,
) -> None:
    """Погасить токен, удалить устройства и обновить список."""

    if callback.data is None:
        return
    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    action, token = parts[1], parts[2]
    payload = await db.claim_action(token, callback.from_user.id, action)
    if payload is None:
        await callback.answer(messages.CONFIRM_EXPIRED, show_alert=True)
        return

    user_id = int(payload.get("user_id") or 0)
    selected, error = await resolve_subscription(
        callback.from_user.id,
        user_id,
        settings,
        remnawave,
    )
    if error or selected is None:
        await callback.answer(error or messages.NO_ACTIVE_TEXT, show_alert=True)
        return

    subscription = title(selected)
    try:
        if action == "delete_all_devices":
            devices = await remnawave.devices(user_id)
            count = len(devices)
            await remnawave.delete_all_devices(user_id)
            await db.delete_all_device_notes(callback.from_user.id, user_id)
            for device in devices:
                await db.forget_known_device(
                    user_id,
                    str(device.get("hwid") or ""),
                )
            result = messages.DELETE_ALL_DONE.format(count=count)
        else:
            hwid = str(payload.get("hwid") or "")
            await remnawave.delete_device(user_id, hwid)
            await db.delete_device_note(callback.from_user.id, user_id, hwid)
            # Устройство должно снова считаться новым, если вернётся.
            await db.forget_known_device(user_id, hwid)
            result = messages.DELETE_DEVICE_DONE
    except RemnawaveError:
        await db.audit(
            actor_telegram_id=callback.from_user.id,
            action=action,
            status="failed",
            subscription_name=subscription,
            details=payload,
        )
        await callback.answer(messages.DELETE_FAILED, show_alert=True)
        return

    await db.audit(
        actor_telegram_id=callback.from_user.id,
        action=action,
        status="ok",
        subscription_name=subscription,
        details=payload,
    )

    built = await build_list(
        db,
        remnawave,
        callback.from_user.id,
        user_id,
        subscription,
        page=int(payload.get("page") or 0),
        limit=device_limit(selected),
    )
    if built is not None:
        await edit_message(callback, built[0], built[1])
    else:
        await edit_message(callback, result)
    await callback.answer(result)


@router.callback_query(F.data.startswith("dx:"))
async def cancel_action(callback: CallbackQuery) -> None:
    """Отменить подтверждение; токен просто перестаёт использоваться."""

    if callback.data is None:
        return
    await edit_message(callback, messages.ACTION_CANCELLED)
    await callback.answer()
