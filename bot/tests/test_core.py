"""Быстрые тесты без сети и PostgreSQL: форматирование, доступ, кэш нод."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime

import httpx
import pytest
from aiogram.types import CallbackQuery, Chat, Message

from app.config import Settings, _parse_node_map
from app.handlers.discount import discount_card
from app.middleware import PrivateChatMiddleware, chat_type_of
from app.modules import messages
from app.modules.access import for_feature
from app.modules.device_monitor import DeviceMonitorService, missing_hwids
from app.modules.devices import (
    device_limit,
    device_name,
    find_device,
    format_device_list,
)
from app.modules.keyboards import (
    BTN_TELEGRAM_ID,
    confirm_action,
    devices_keyboard,
    main_menu,
)
from app.modules.node_monitor import node_transition
from app.modules.node_traffic import (
    NodeSpeed,
    NodeTrafficTracker,
    interface_speed,
    mbps,
)
from app.modules.nodes import (
    NodesCache,
    NodesSnapshot,
    country_flag,
    display_width,
    format_nodes,
)
from app.modules.reminders import days_left, next_cycle, traffic_percent
from app.modules.remnawave import RemnawaveClient, RemnawaveError
from app.modules.subscriptions import (
    format_card,
    format_datetime,
    humanize_bytes,
    is_active,
)
from app.modules.sync import row_from_user
from app.modules.ui import is_not_modified
from app.modules.webapi import WebApiClient, parse_web_login

ACTIVE = {"id": 14, "username": "ivan", "status": "ACTIVE"}
EXPIRED = {"id": 15, "username": "old", "status": "EXPIRED"}

DEVICES = [
    {
        "hwid": "hw1abcdef",
        "deviceModel": "Pixel 7",
        "platform": "Android",
        "osVersion": "14",
        "requestIp": "203.0.113.5",
        "createdAt": "2026-11-01T10:00:00Z",
        "updatedAt": "2026-11-29T14:39:00Z",
    },
    {
        "hwid": "hw2abcdef",
        "platform": "iOS",
        "osVersion": "18.1",
        "requestIp": None,
        "createdAt": "2026-11-20T18:30:00Z",
        "updatedAt": "2026-11-30T08:00:00Z",
        "userAgent": "Happ/3.0.0",
    },
]


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        telegram_bot_token="123456789:TESTTOKEN1234567890",
        remnawave_base_url="https://panel.test",
        remnawave_api_token="token",
        remnawave_node_map=(
            '{"msk": {"uuid": "u1", "name": "Москва"},'
            ' "ams": {"uuid": "u2", "name": "Амстердам"}}'
        ),
        admin_telegram_ids="111",
    )


# --- Карта нод ---


def test_node_map_new_format() -> None:
    parsed = _parse_node_map('{"vps-msk-1": {"uuid": "u1", "name": "Москва"}}')
    assert parsed["vps-msk-1"].uuid == "u1"
    assert parsed["vps-msk-1"].name == "Москва"


def test_node_map_legacy_format() -> None:
    parsed = _parse_node_map('{"vps-msk-1": "u1"}')
    assert parsed["vps-msk-1"].name == "vps-msk-1"


def test_node_map_requires_uuid() -> None:
    with pytest.raises(ValueError):
        _parse_node_map('{"vps-msk-1": {"name": "Москва"}}')


def test_node_map_rejects_broken_json() -> None:
    with pytest.raises(ValueError):
        _parse_node_map('{"vps-msk-1": }')


# --- Подписка ---


def test_humanize_bytes() -> None:
    assert humanize_bytes(0) == "0 Б"
    assert humanize_bytes(1024) == "1.00 КБ"
    assert humanize_bytes(1024**3) == "1.00 ГБ"


def test_is_active_exact_status() -> None:
    assert is_active(ACTIVE)
    assert not is_active(EXPIRED)
    assert not is_active({})


def test_format_card_escapes_and_handles_unlimited() -> None:
    card = format_card(
        {
            **ACTIVE,
            "username": "ivan<&>",
            "trafficLimitBytes": 0,
            "expireAt": "2026-12-31T21:00:00Z",
            "userTraffic": {"usedTrafficBytes": 1024**2},
            "subscriptionUrl": "https://sub.test/a?x=1&y=2",
        }
    )
    assert "Подписка: <code>ivan&lt;&amp;&gt;</code>" in card
    assert "Мой VPN ID: <code>14</code>" in card
    assert "Статус: <code>ACTIVE</code>" in card
    assert "Действует до: <code>01.01.2027 00:00 MSK</code>" in card
    assert "Лимит: без ограничений" in card
    assert "Использовано: <code>1.00 МБ</code>" in card
    assert "Ссылка подписки:" in card
    assert "<code>https://sub.test/a?x=1&amp;y=2</code>" in card
    assert "Не передавайте эту ссылку другим людям." in card


# --- Устройства ---


def test_device_name_prefers_model_then_agent() -> None:
    assert device_name(DEVICES[0]) == "Pixel 7 · Android · 14"
    assert device_name(DEVICES[1]) == "iOS · 18.1"


def test_find_device_checks_hwid_prefix() -> None:
    assert find_device(DEVICES, 0, "hw1abcde") is DEVICES[0]
    assert find_device(DEVICES, 1, "hw1abcde") is None
    assert find_device(DEVICES, 5, "hw1abcde") is None


def test_format_device_list_with_note() -> None:
    text = format_device_list("ivan", DEVICES, {"hw1abcdef": "Ноутбук"})
    assert "Всего устройств: 2" in text
    assert "1. Android: <code>Pixel 7</code>" in text
    assert "OS: <code>14</code>" in text
    assert "Приложение: <code>Happ/3.0.0</code>" in text
    assert "IP: —" in text
    assert "Добавлено: <code>01.11.2026 13:00 MSK</code>" in text
    assert "Обновлено: <code>29.11.2026 17:39 MSK</code>" in text
    assert "Примечание: <code>Ноутбук</code>" in text


def test_format_datetime_zone_suffix() -> None:
    assert format_datetime("2026-11-29T14:39:00Z", with_zone=True) == (
        "29.11.2026 17:39 MSK"
    )
    assert format_datetime(None, with_zone=True) == "—"


def test_device_limit_in_header() -> None:
    with_limit = format_device_list("ivan", DEVICES, {}, limit=6)
    assert "Всего устройств: 2 из 6" in with_limit

    without_limit = format_device_list("ivan", DEVICES, {})
    assert "Всего устройств: 2" in without_limit
    assert " из " not in without_limit


def test_device_limit_parsing() -> None:
    assert device_limit({"hwidDeviceLimit": 6}) == 6
    assert device_limit({"hwidDeviceLimit": "3"}) == 3
    assert device_limit({"hwidDeviceLimit": 0}) is None
    assert device_limit({"hwidDeviceLimit": None}) is None
    assert device_limit({}) is None


def test_device_list_paginates() -> None:
    many = [dict(DEVICES[0], hwid=f"hw{index}") for index in range(12)]

    first = format_device_list("ivan", many, {})
    assert "Страница 1 из 3" in first
    assert "1. Android: <code>Pixel 7</code>" in first
    assert "6. Android" not in first

    last = format_device_list("ivan", many, {}, page=2)
    assert "Страница 3 из 3" in last
    assert "11. Android" in last
    assert "12. Android" in last

    clamped = format_device_list("ivan", many, {}, page=99)
    assert "Страница 3 из 3" in clamped


def test_devices_keyboard_pagination() -> None:
    many = [dict(DEVICES[0], hwid=f"hw{index}") for index in range(12)]

    first = devices_keyboard(many, 14)
    data = [button.callback_data for row in first.inline_keyboard for button in row]
    assert "dpage:14:1" in data
    assert "dpage:14:0" not in data
    assert "dref:14:0" in data
    assert any(item.startswith("dd:14:0:") for item in data)

    last = devices_keyboard(many, 14, page=2)
    data = [button.callback_data for row in last.inline_keyboard for button in row]
    assert "dpage:14:1" in data
    assert "dpage:14:3" not in data
    assert any(item.startswith("dd:14:10:") for item in data)


# --- Доступ ---


def test_for_feature_filters_expired(settings: Settings) -> None:
    assert for_feature([EXPIRED], telegram_id=333, settings=settings) == []
    assert for_feature([ACTIVE, EXPIRED], telegram_id=333, settings=settings) == [
        ACTIVE
    ]


def test_admin_sees_expired(settings: Settings) -> None:
    assert for_feature([EXPIRED], telegram_id=111, settings=settings) == [EXPIRED]


def test_status_check_can_be_disabled(settings: Settings) -> None:
    relaxed = settings.model_copy(update={"require_active_subscription": False})
    assert for_feature([EXPIRED], telegram_id=333, settings=relaxed) == [EXPIRED]


# --- Клавиатуры ---


def test_callback_data_fits_telegram_limit() -> None:
    keyboard = devices_keyboard(DEVICES, 123456789012345678)
    confirm = confirm_action("reissue", "A" * 22, prefix="r")
    values = [
        button.callback_data
        for row in keyboard.inline_keyboard + confirm.inline_keyboard
        for button in row
    ]
    assert all(len(value.encode()) <= 64 for value in values)


def test_confirm_action_prefixes() -> None:
    keyboard = confirm_action("reissue", "T", prefix="r")
    values = [
        button.callback_data for row in keyboard.inline_keyboard for button in row
    ]
    assert values == ["rc:reissue:T", "rx:reissue:T"]


def test_is_not_modified_detects_telegram_reply() -> None:
    assert is_not_modified(
        RuntimeError(
            "Telegram server says - Bad Request: message is not modified: "
            "specified new message content and reply markup are exactly the same"
        )
    )
    assert not is_not_modified(RuntimeError("Bad Request: message to edit not found"))


# --- Серверы ---


def test_format_nodes_groups_and_totals(settings: Settings) -> None:
    snapshot = NodesSnapshot(
        nodes=[
            {
                "uuid": "u2",
                "name": "ams",
                "isConnected": False,
                "usersOnline": 0,
            },
            {
                "uuid": "u1",
                "name": "msk",
                "countryCode": "RU",
                "isConnected": True,
                "usersOnline": 42,
            },
        ],
        fetched_at=datetime.now(UTC),
        fresh=True,
    )
    text = format_nodes(snapshot, settings)
    assert "🟢 <b>Доступны</b>" in text
    assert "• 🇷🇺 Москва — пользователей онлайн: 42" in text
    assert "🔴 <b>Недоступны</b>" in text
    assert "• Амстердам" in text
    assert "Онлайн всего: 42" in text
    assert "Нода не отдаёт статистику интерфейса" in text
    assert "Обновлено:" in text


def test_format_nodes_shows_speed(settings: Settings) -> None:
    snapshot = NodesSnapshot(
        nodes=[
            {
                "uuid": "u1",
                "name": "msk",
                "isConnected": True,
                "usersOnline": 3,
            }
        ],
        fetched_at=datetime.now(UTC),
        fresh=True,
    )
    text = format_nodes(
        snapshot,
        settings,
        {"u1": NodeSpeed(download_mbps=12.34, upload_mbps=1.5)},
    )
    assert "<pre>" in text
    assert "↓12.3" in text
    assert "↑1.5" in text
    assert "Итого" in text


def test_country_flag() -> None:
    assert country_flag("NL") == "🇳🇱"
    assert country_flag("ru") == "🇷🇺"
    assert country_flag("") == ""
    assert country_flag("RUS") == ""
    assert country_flag(None) == ""


def test_display_width_counts_flags_and_wide_chars() -> None:
    assert display_width("Москва") == 6
    assert display_width("🇷🇺") == 2
    assert display_width("🇷🇺 Москва") == 9
    assert display_width("日本") == 4
    assert display_width("") == 0


def test_load_columns_are_aligned() -> None:
    flagged = Settings(
        telegram_bot_token="123456789:TESTTOKEN1234567890",
        remnawave_base_url="https://panel.test",
        remnawave_api_token="token",
        remnawave_node_map=(
            '{"a": {"uuid": "u1", "name": "🇷🇺 Москва"},'
            ' "b": {"uuid": "u2", "name": "🇳🇱 Нидерланды"}}'
        ),
    )
    snapshot = NodesSnapshot(
        nodes=[
            {"uuid": "u1", "isConnected": True, "usersOnline": 1},
            {"uuid": "u2", "isConnected": True, "usersOnline": 2},
        ],
        fetched_at=datetime.now(UTC),
        fresh=True,
    )
    text = format_nodes(
        snapshot,
        flagged,
        {
            "u1": NodeSpeed(download_mbps=1.0, upload_mbps=0.5),
            "u2": NodeSpeed(download_mbps=10.0, upload_mbps=1.0),
        },
    )
    load_lines = [line for line in text.splitlines() if "↓" in line]
    assert len(load_lines) == 3

    # Стрелка вплотную к числу, вокруг разделителя ровно по одному пробелу.
    clean = [line.removeprefix("<pre>").removesuffix("</pre>") for line in load_lines]
    # Стрелки вплотную к числам, а обе колонки и разделитель — на одних местах.
    for line in clean:
        assert re.search(r"↓\d+\.\d", line)
        assert re.search(r"↑\d+\.\d$", line)
    assert len({line.index(" · ") for line in clean}) == 1
    assert len({line.index("↑") for line in clean}) == 1


def test_parse_bytes_and_mbps() -> None:
    assert mbps(1_000_000, 1.0) == 8.0
    assert mbps(-1, 1.0) is None
    assert mbps(1_000_000, 0) is None


def test_interface_speed_maps_tx_to_download() -> None:
    node = {
        "uuid": "u1",
        "system": {
            "stats": {
                "interface": {
                    "rxBytesPerSec": 1_250_000,
                    "txBytesPerSec": 12_500_000,
                }
            }
        },
    }
    speed = interface_speed(node)
    assert speed is not None
    assert round(speed.download_mbps, 2) == 100.0
    assert round(speed.upload_mbps, 2) == 10.0


def test_tracker_uses_instant_speed() -> None:
    tracker = NodeTrafficTracker(min_interval=20, max_interval=180)
    node = {
        "uuid": "u1",
        "system": {
            "stats": {
                "interface": {
                    "rxBytesPerSec": 1_250_000,
                    "txBytesPerSec": 12_500_000,
                }
            }
        },
    }
    speeds = tracker.update([node], now=100.0)
    assert round(speeds["u1"].download_mbps, 2) == 100.0
    assert round(speeds["u1"].upload_mbps, 2) == 10.0


def test_tracker_fallback_uses_totals() -> None:
    tracker = NodeTrafficTracker(min_interval=20, max_interval=180)
    first = [
        {
            "uuid": "u1",
            "system": {"stats": {"interface": {"rxTotal": 0, "txTotal": 0}}},
        }
    ]
    assert tracker.update(first, now=0.0) == {}

    second = [
        {
            "uuid": "u1",
            "system": {
                "stats": {
                    "interface": {
                        "rxTotal": 1_250_000,
                        "txTotal": 12_500_000,
                    }
                }
            },
        }
    ]
    speeds = tracker.update(second, now=60.0)
    assert round(speeds["u1"].download_mbps, 2) == 1.67
    assert round(speeds["u1"].upload_mbps, 2) == 0.17


def test_tracker_resets_after_long_gap() -> None:
    tracker = NodeTrafficTracker(min_interval=20, max_interval=180)
    idle = [
        {
            "uuid": "u1",
            "system": {"stats": {"interface": {"rxTotal": 0, "txTotal": 0}}},
        }
    ]
    tracker.update(idle, now=0.0)

    busy = [
        {
            "uuid": "u1",
            "system": {"stats": {"interface": {"rxTotal": 999, "txTotal": 999}}},
        }
    ]
    assert tracker.update(busy, now=1000.0) == {}
    assert tracker.speeds() == {}


class _FakeRemnawave:
    def __init__(self, *, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail
        self.nodes_data = [{"uuid": "u1", "name": "msk", "isConnected": True}]

    async def nodes(self) -> list[dict[str, object]]:
        self.calls += 1
        if self.fail:
            raise RemnawaveError(503, "busy")
        return self.nodes_data


def test_nodes_cache_reuses_response() -> None:
    client = _FakeRemnawave()
    cache = NodesCache(60)
    first = asyncio.run(cache.get(client))
    second = asyncio.run(cache.get(client))
    assert first is not None and second is not None
    assert first.fresh and second.fresh
    assert client.calls == 1


def test_nodes_cache_returns_stale_after_failure() -> None:
    client = _FakeRemnawave()
    cache = NodesCache(0)
    asyncio.run(cache.get(client))
    client.fail = True
    snapshot = asyncio.run(cache.get(client))
    assert snapshot is not None
    assert snapshot.fresh is False


def test_nodes_cache_without_data_returns_none() -> None:
    cache = NodesCache(0)
    assert asyncio.run(cache.get(_FakeRemnawave(fail=True))) is None


# --- Группы игнорируются ---


def test_chat_type_of_group_message() -> None:
    chat = Chat.model_construct(id=-100123, type="group")
    message = Message.model_construct(chat=chat)
    assert chat_type_of(message) == "group"


def test_chat_type_of_private_callback() -> None:
    chat = Chat.model_construct(id=42, type="private")
    message = Message.model_construct(chat=chat)
    callback = CallbackQuery.model_construct(message=message)
    assert chat_type_of(callback) == "private"


def test_chat_type_of_unknown_event() -> None:
    assert chat_type_of(object()) is None


def test_group_messages_are_dropped() -> None:
    middleware = PrivateChatMiddleware()
    handled: list[object] = []

    async def handler(event: object, data: dict[str, object]) -> str:
        handled.append(event)
        return "ok"

    group = Message.model_construct(chat=Chat.model_construct(id=-1, type="supergroup"))
    assert asyncio.run(middleware(handler, group, {})) is None  # type: ignore[arg-type]
    assert handled == []

    private = Message.model_construct(chat=Chat.model_construct(id=1, type="private"))
    assert asyncio.run(middleware(handler, private, {})) == "ok"  # type: ignore[arg-type]
    assert len(handled) == 1


# --- Фоновые задачи ---


def test_days_left_rounds_up() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert days_left(datetime(2026, 12, 8, 12, 0, tzinfo=UTC), now) == 7
    assert days_left(datetime(2026, 12, 7, 18, 0, tzinfo=UTC), now) == 7
    assert days_left(datetime(2026, 11, 30, 12, 0, tzinfo=UTC), now) == 0
    assert days_left(None, now) is None


def test_traffic_percent() -> None:
    assert traffic_percent(80, 100) == 80
    assert traffic_percent(96, 100) == 96
    assert traffic_percent(10, 0) is None


def test_next_cycle_detects_reset() -> None:
    assert next_cycle(None, 100) == (100, 1)
    assert next_cycle({"last_used_bytes": 100, "cycle": 1}, 150) == (150, 1)
    assert next_cycle({"last_used_bytes": 100, "cycle": 1}, 10) == (10, 2)


def test_node_transition_alerts_after_threshold() -> None:
    assert node_transition(connected=False, streak=0, alerted=False, threshold=3) == (
        1,
        False,
        False,
    )
    assert node_transition(connected=False, streak=2, alerted=False, threshold=3) == (
        3,
        True,
        False,
    )
    assert node_transition(connected=False, streak=5, alerted=True, threshold=3) == (
        6,
        False,
        False,
    )


def test_node_transition_recovery() -> None:
    assert node_transition(connected=True, streak=4, alerted=True, threshold=3) == (
        0,
        False,
        True,
    )
    assert node_transition(connected=True, streak=0, alerted=False, threshold=3) == (
        0,
        False,
        False,
    )


def test_guest_menu_has_only_id_button() -> None:
    guest = [button.text for row in main_menu(full=False).keyboard for button in row]
    assert guest == [BTN_TELEGRAM_ID]

    full = [button.text for row in main_menu().keyboard for button in row]
    assert len(full) == 6
    assert BTN_TELEGRAM_ID in full


def test_delete_device_confirmation_explains_reappearance() -> None:
    text = messages.DELETE_DEVICE_CONFIRM.format(
        title="budnikov_ra",
        name="Android / SM-A566E",
        os="17",
        hwid="609ae440ba834f6c",
    )
    assert "пропадёт только из базы VPN" in text
    assert "Перевыпустить подписку" in text
    assert "609ae440ba834f6c" in text


class _FakeDeviceDb:
    """Минимум методов, которые нужны монитору устройств."""

    def __init__(self) -> None:
        self.baseline_done = False
        self.upserted = 0

    async def baseline_completed(self) -> bool:
        return self.baseline_done

    async def feature_enabled(self, feature: str) -> bool:
        return True

    async def active_subscriptions(self) -> list[dict[str, object]]:
        return [{"remnawave_user_id": 1, "telegram_id": 42, "username": "u"}]

    async def device_candidates(self, limit: int) -> list[dict[str, object]]:
        return await self.active_subscriptions()

    async def known_devices(self, user_id: int) -> list[dict[str, object]]:
        return []

    async def upsert_known_device(self, **kwargs: object) -> None:
        self.upserted += 1

    async def bump_missing_device(self, user_id: int, hwid: str) -> bool:
        return False

    async def mark_device_checks(self, user_ids: list[int]) -> None:
        return None

    async def complete_baseline(self) -> None:
        self.baseline_done = True


class _FakeDevicesRemnawave:
    async def devices(self, user_id: int) -> list[dict[str, object]]:
        return [
            {
                "hwid": "abc123",
                "platform": "Android",
                "deviceModel": "Test",
                "ip": "1.2.3.4",
            }
        ]


class _FakeNotifications:
    def __init__(self) -> None:
        self.texts: list[str] = []

    async def notify(
        self,
        *,
        chat_id: int,
        text: str,
        kind: str,
        cooldown_key: str | None = None,
        delay_seconds: int = 0,
    ) -> bool:
        self.texts.append(text)
        return True


def test_baseline_does_not_send_notifications(settings: Settings) -> None:
    db = _FakeDeviceDb()
    notifications = _FakeNotifications()
    service = DeviceMonitorService(
        db=db,  # type: ignore[arg-type]
        settings=settings,
        remnawave=_FakeDevicesRemnawave(),  # type: ignore[arg-type]
        notifications=notifications,  # type: ignore[arg-type]
    )

    result = asyncio.run(service.run_once())
    assert result == {"checked": 1, "new": 0}
    assert notifications.texts == []
    assert db.upserted == 1
    assert db.baseline_done is True


def test_new_device_notice_escapes_html(settings: Settings) -> None:
    notifications = _FakeNotifications()
    service = DeviceMonitorService(
        db=_FakeDeviceDb(),  # type: ignore[arg-type]
        settings=settings,
        remnawave=_FakeDevicesRemnawave(),  # type: ignore[arg-type]
        notifications=notifications,  # type: ignore[arg-type]
    )

    asyncio.run(
        service._notify_new(
            42,
            1,
            "sub <b>",
            {
                "hwid": "abc",
                "platform": "Android",
                "deviceModel": "<script>",
                "ip": "1.2.3.4",
            },
        )
    )
    text = notifications.texts[0]
    assert "&lt;script&gt;" in text
    assert "&lt;b&gt;" in text
    assert "Обнаружено:" in text


def test_delete_all_confirmation_explains_reappearance() -> None:
    text = messages.DELETE_ALL_CONFIRM.format(title="budnikov_ra", count=3)
    assert "Устройств: 3" in text
    assert "пропадут только из базы VPN" in text
    assert "Перевыпустить подписку" in text


def test_reissue_confirmation_promises_new_link() -> None:
    text = messages.REISSUE_CONFIRM.format(title="budnikov_ra")
    assert "Старая ссылка подписки перестанет работать" in text
    assert "удалены из базы VPN" in text
    assert "1. budnikov_ra" in text
    assert "останется прежней" not in text


def test_revoke_subscription_is_full(settings: Settings) -> None:
    requests: list[tuple[str, str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content) if request.content else {}
        requests.append((request.method, request.url.path, payload))
        return httpx.Response(200, json={"response": {"id": 7}})

    client = RemnawaveClient(settings)
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="https://panel.test",
    )
    asyncio.run(client.revoke_subscription(7))
    asyncio.run(client.delete_all_devices(7))

    revoke = next(item for item in requests if item[1].endswith("/revoke"))
    devices = next(
        item for item in requests if item[1] == "/api/hwid/devices/delete-all"
    )
    assert revoke[2]["revokeOnlyPasswords"] is False
    assert devices[2]["userId"] == 7


def test_missing_hwids() -> None:
    assert missing_hwids({"a", "b"}, {"a"}) == {"b"}
    assert missing_hwids({"a"}, {"a", "b"}) == set()


def test_sync_row_from_user() -> None:
    row = row_from_user(
        {
            "id": 14,
            "telegramId": 123,
            "username": "ivan",
            "status": "ACTIVE",
            "expireAt": "2026-12-31T21:00:00.000Z",
            "trafficLimitBytes": 100,
            "userTraffic": {"usedTrafficBytes": 42},
            "subscriptionUrl": "https://sub.test/a",
            "shortUuid": "abc",
        }
    )
    assert row["remnawave_user_id"] == 14
    assert row["telegram_id"] == 123
    assert row["used_bytes"] == 42.0
    assert row["expire_at"] is not None
    assert row["expire_at"].tzinfo is not None


def test_sync_row_without_telegram() -> None:
    row = row_from_user({"id": 15, "telegramId": None, "status": "EXPIRED"})
    assert row["telegram_id"] is None
    assert row["used_bytes"] == 0.0
    assert row["expire_at"] is None


# --- Вход в кабинет через web API ---


def web_settings() -> Settings:
    """Настройки бота с включённым web API кабинета."""

    return Settings(
        telegram_bot_token="123456789:TESTTOKEN1234567890",
        remnawave_base_url="https://panel.test",
        remnawave_api_token="token",
        web_api_url="https://cabinet.test",
        web_api_token="web-token",
    )


def test_parse_web_login() -> None:
    token = "a" * 32
    assert parse_web_login(f"web_{token}") == token
    assert parse_web_login(token) is None
    assert parse_web_login(None) is None
    assert parse_web_login("") is None
    assert parse_web_login("web_short") is None
    assert parse_web_login("web_" + "a" * 129) is None


def test_webapi_confirm_sends_bearer() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(204)

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(handler))
    confirmed = asyncio.run(client.confirm_web_login("a" * 32, 123, "ivan"))
    asyncio.run(client.close())

    assert confirmed is True
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST"
    assert request.url.path == "/api/v1/auth/telegram/confirm"
    assert request.headers["Authorization"] == "Bearer web-token"
    assert json.loads(request.content) == {
        "token": "a" * 32,
        "telegram_id": 123,
        "username": "ivan",
    }


def test_webapi_confirm_reports_failure() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = WebApiClient(
        web_settings(),
        transport=httpx.MockTransport(server_error),
    )
    assert asyncio.run(client.confirm_web_login("a" * 32, 1, None)) is False
    asyncio.run(client.close())


def test_webapi_confirm_survives_network_error() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("нет сети", request=request)

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(broken))
    assert asyncio.run(client.confirm_web_login("a" * 32, 1, None)) is False
    asyncio.run(client.close())


def test_webapi_disabled_without_url(settings: Settings) -> None:
    client = WebApiClient(settings)
    assert client.enabled is False
    assert asyncio.run(client.confirm_web_login("a" * 32, 1, None)) is False
    asyncio.run(client.close())


def test_webapi_fetch_config() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/bot/config"
        return httpx.Response(
            200,
            json={
                "flags": {"reissue": False, "device_monitor": True},
                "maintenance": False,
                "updated_at": "2026-11-30T20:00:00Z",
            },
        )

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(handler))
    config = asyncio.run(client.fetch_config())
    asyncio.run(client.close())

    assert config is not None
    assert config["flags"]["reissue"] is False


def test_webapi_fetch_config_returns_none_on_error() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = WebApiClient(
        web_settings(),
        transport=httpx.MockTransport(server_error),
    )
    assert asyncio.run(client.fetch_config()) is None
    asyncio.run(client.close())


def test_webapi_fetch_config_survives_network_error() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("нет сети", request=request)

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(broken))
    assert asyncio.run(client.fetch_config()) is None
    asyncio.run(client.close())


def test_webapi_heartbeat_payload() -> None:
    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/bot/heartbeat"
        calls.append(json.loads(request.content))
        return httpx.Response(204)

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(handler))
    sent = asyncio.run(
        client.send_heartbeat(
            {
                "version": "1.2.0",
                "subscriptions": 70,
                "active": 59,
                "outbox_failed": 2,
                "nodes_online": 9,
                "uptime_seconds": 12345,
            }
        )
    )
    asyncio.run(client.close())

    assert sent is True
    assert calls[0]["subscriptions"] == 70
    assert calls[0]["nodes_online"] == 9


def test_webapi_heartbeat_disabled_without_url(settings: Settings) -> None:
    client = WebApiClient(settings)
    assert asyncio.run(client.send_heartbeat({"version": "1.0"})) is False
    asyncio.run(client.close())


# --- Скидка из кабинета ---


def test_webapi_fetch_discount() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/discounts/by-telegram/123"
        return httpx.Response(
            200,
            json={
                "telegram_id": 123,
                "has_discount": True,
                "percent": 15,
                "expires_at": "2026-12-31T20:59:59Z",
                "reason": "Лояльность",
                "source": "manual",
            },
        )

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(handler))
    discount = asyncio.run(client.fetch_discount(123))
    asyncio.run(client.close())

    assert discount is not None
    assert discount["percent"] == 15


def test_webapi_fetch_discount_returns_none_on_error() -> None:
    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = WebApiClient(
        web_settings(),
        transport=httpx.MockTransport(server_error),
    )
    assert asyncio.run(client.fetch_discount(1)) is None
    asyncio.run(client.close())


def test_webapi_fetch_discount_survives_network_error() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("нет сети", request=request)

    client = WebApiClient(web_settings(), transport=httpx.MockTransport(broken))
    assert asyncio.run(client.fetch_discount(1)) is None
    asyncio.run(client.close())


def test_discount_card_shows_percent_and_date() -> None:
    text = discount_card(
        {
            "percent": 15,
            "expires_at": "2026-12-31T20:59:59Z",
            "reason": "Лояльность",
        }
    )

    assert "15%" in text
    assert "31.12.2026" in text
    assert "Лояльность" in text


def test_discount_card_without_expiry() -> None:
    text = discount_card({"percent": 10, "expires_at": None, "reason": None})

    assert "без ограничения" in text
    assert "Причина" not in text


def test_discount_card_escapes_reason() -> None:
    text = discount_card({"percent": 5, "expires_at": None, "reason": "<b>взлом</b>"})

    assert "&lt;b&gt;" in text
    assert "<b>взлом</b>" not in text


def test_discount_card_handles_bad_percent() -> None:
    text = discount_card({"percent": None, "expires_at": None})

    assert "0%" in text
