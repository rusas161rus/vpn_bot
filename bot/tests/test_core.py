"""Быстрые тесты без сети и PostgreSQL: форматирование, доступ, кэш нод."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from app.config import Settings, _parse_node_map
from app.modules.access import for_feature
from app.modules.device_monitor import missing_hwids, new_hwids
from app.modules.devices import (
    device_limit,
    device_name,
    find_device,
    format_device_list,
)
from app.modules.keyboards import confirm_action, devices_keyboard
from app.modules.node_monitor import node_transition
from app.modules.nodes import NodesCache, NodesSnapshot, format_nodes
from app.modules.reminders import days_left, next_cycle, traffic_percent
from app.modules.remnawave import RemnawaveError
from app.modules.subscriptions import (
    format_card,
    format_datetime,
    humanize_bytes,
    is_active,
)
from app.modules.sync import row_from_user
from app.modules.ui import is_not_modified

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


def test_format_nodes_order_total_and_missing(settings: Settings) -> None:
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
                "isConnected": True,
                "usersOnline": 42,
                "system": {
                    "stats": {
                        "memoryUsed": 41,
                        "memoryFree": 59,
                        "loadAvg": [0.345],
                    }
                },
            },
        ],
        fetched_at=datetime.now(UTC),
        fresh=True,
    )
    text = format_nodes(snapshot, settings)
    assert text.index("Москва") < text.index("Амстердам")
    assert "онлайн: 42" in text
    assert "нагрузка: 0.34" in text
    assert "память: 41%" in text
    assert "сервер недоступен" in text
    assert "Всего онлайн: 42" in text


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


def test_device_sets() -> None:
    assert new_hwids({"a"}, {"a", "b"}) == {"b"}
    assert missing_hwids({"a", "b"}, {"a"}) == {"b"}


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
