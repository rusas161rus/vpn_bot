"""«Доступные сервера»: состояние нод из панели."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.config import Settings
from app.modules import messages
from app.modules.access import has_subscription
from app.modules.keyboards import BTN_SERVERS, main_menu
from app.modules.node_traffic import NodeTrafficTracker
from app.modules.nodes import NodesCache, format_nodes
from app.modules.remnawave import RemnawaveClient

router = Router(name="servers")


@router.message(Command("servers"))
@router.message(F.text == BTN_SERVERS)
async def servers_menu(
    message: Message,
    settings: Settings,
    remnawave: RemnawaveClient,
    nodes_cache: NodesCache,
    node_traffic: NodeTrafficTracker,
) -> None:
    """Показать список серверов, онлайн и фактическую нагрузку."""

    if message.from_user is None:
        return

    # Раздел доступен только тем, чей Telegram привязан к подписке.
    access = await has_subscription(
        message.from_user.id,
        settings,
        remnawave,
    )
    if access is False:
        await message.answer(
            messages.ACCESS_PENDING_TEXT,
            reply_markup=main_menu(full=False),
        )
        return

    if not settings.node_map:
        await message.answer(messages.SERVERS_NOT_CONFIGURED)
        return

    snapshot = await nodes_cache.get(remnawave)
    if snapshot is None:
        await message.answer(messages.SERVERS_UNAVAILABLE)
        return

    # Скорость считается из того же ответа: интерфейс ноды в байтах в секунду.
    speeds = node_traffic.update(snapshot.nodes)
    await message.answer(
        format_nodes(snapshot, settings, speeds),
        parse_mode="HTML",
    )
