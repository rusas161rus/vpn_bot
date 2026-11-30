"""«Доступные сервера»: состояние нод из панели."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from app.config import Settings
from app.modules import messages
from app.modules.keyboards import BTN_SERVERS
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
) -> None:
    """Показать список серверов и суммарный онлайн."""

    if not settings.node_map:
        await message.answer(messages.SERVERS_NOT_CONFIGURED)
        return

    snapshot = await nodes_cache.get(remnawave)
    if snapshot is None:
        await message.answer(messages.SERVERS_UNAVAILABLE)
        return

    await message.answer(
        format_nodes(snapshot, settings),
        parse_mode="HTML",
    )
