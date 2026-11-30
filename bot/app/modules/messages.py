"""Все тексты, которые видит пользователь."""

from __future__ import annotations

MENU_HINT = "Выберите раздел:"

HELP_TEXT = (
    "<b>Что умеет бот</b>\n\n"
    "🔗 <b>Моя подписка</b> — ссылка, срок и остаток трафика.\n"
    "📱 <b>Мои устройства</b> — авторизованные устройства и примечания.\n"
    "🌍 <b>Доступные сервера</b> — состояние серверов и число подключений.\n"
    "🎁 <b>Моя скидка</b> — действующая скидка и приглашённые пользователи.\n"
    "♻️ <b>Перевыпуск подписки</b> — новый ключ при сохранении ссылки.\n"
    "🪪 <b>Мой Telegram ID</b> — ваш ID в Telegram.\n\n"
    "Персональные функции доступны только в личном чате."
)

FEATURE_SOON_TEXT = "Этот раздел ещё в разработке и появится позже."

UNKNOWN_TEXT = "Выберите раздел меню или откройте /help."

# --- Общие отказы ---

PRIVATE_ONLY_TEXT = "Персональные функции доступны только в личном чате."

ACCESS_PENDING_TEXT = (
    "Ваш Telegram ещё не привязан к подписке.\n\n"
    "Пока доступна только кнопка «🪪 Мой Telegram ID» — пришлите этот ID "
    "менеджеру, чтобы его привязали к подписке. После привязки появятся "
    "остальные разделы."
)

ACCESS_DENIED_TEXT = (
    "Доступ закрыт: ваш Telegram не привязан к подписке.\n\n"
    "Обратитесь к администратору, чтобы привязать Telegram ID."
)

NO_ACTIVE_TEXT = (
    "Подписка неактивна, поэтому этот раздел недоступен.\n\n"
    "Продлите подписку и обратитесь к администратору."
)

REMNAWAVE_UNAVAILABLE_TEXT = "Не удалось получить данные из панели. Попробуйте позже."

STALE_LIST_TEXT = "Список устарел. Откройте «Мои устройства» заново."

# --- Telegram ID ---

TELEGRAM_ID_TEMPLATE = "Ваш Telegram ID: <code>{telegram_id}</code>"

# --- Подписка ---

PICK_SUBSCRIPTION_TEXT = "У вас несколько подписок. Выберите нужную:"

SUBSCRIPTION_TITLE = "🔗 <b>Моя подписка</b>"

SUBSCRIPTION_NAME = "Подписка: <code>{value}</code>"

SUBSCRIPTION_VPN_ID = "Мой VPN ID: <code>{value}</code>"

SUBSCRIPTION_STATUS = "Статус: <code>{value}</code>"

SUBSCRIPTION_EXPIRE = "Действует до: <code>{value}</code>"

SUBSCRIPTION_LIMIT = "Лимит: <code>{value}</code>"

SUBSCRIPTION_LIMIT_UNLIMITED = "Лимит: без ограничений"

SUBSCRIPTION_USED = "Использовано: <code>{value}</code>"

SUBSCRIPTION_LINK_TITLE = "<b>Ссылка подписки:</b>"

SUBSCRIPTION_LINK_VALUE = "<code>{value}</code>"

SUBSCRIPTION_LINK_WARNING = "Не передавайте эту ссылку другим людям."

SUBSCRIPTION_NO_LINK = "Ссылка: недоступна"

# --- Устройства ---

PICK_DEVICE_SUBSCRIPTION_TEXT = "Выберите подписку, чтобы увидеть её устройства:"

DEVICES_HEADER = "<b>Устройства подписки «{title}»</b>\nВсего устройств: {count}"

DEVICES_HEADER_LIMIT = (
    "<b>Устройства подписки «{title}»</b>\nВсего устройств: {count} из {limit}"
)

DEVICES_EMPTY = (
    "Устройств пока нет.\n"
    "Подключитесь к серверу с любого клиента — устройство появится здесь."
)

DEVICES_PAGE = "Страница {page} из {pages}"

DEVICE_HEADER_PAIR = "{index}. {label}: <code>{value}</code>"

DEVICE_HEADER_SINGLE = "{index}. <code>{value}</code>"

DEVICE_HEADER_PLAIN = "{index}. {title}"

DEVICE_OS = "OS: <code>{value}</code>"

DEVICE_APP = "Приложение: <code>{value}</code>"

DEVICE_IP = "IP: <code>{value}</code>"

DEVICE_IP_EMPTY = "IP: —"

DEVICE_HWID = "HWID: <code>{value}</code>"

DEVICE_ADDED = "Добавлено: <code>{value}</code>"

DEVICE_UPDATED = "Обновлено: <code>{value}</code>"

DEVICE_NOTE_LINE = "Примечание: <code>{note}</code>"

NOTE_PROMPT = (
    "Отправьте примечание для устройства «{name}» одним сообщением.\n"
    "Чтобы удалить примечание, отправьте «-»."
)

NOTE_SAVED = "Примечание сохранено."

NOTE_DELETED = "Примечание удалено."

DELETE_DEVICE_CONFIRM = (
    "⚠️ Подтвердить удаление устройства?\n\n"
    "Подписка: {title}\n"
    "Устройство: {name}\n"
    "OS: {os}\n"
    "HWID: {hwid}\n\n"
    "После удаления устройство пропадёт только из базы VPN ❗️\n"
    "Сохранённое в боте примечание к этому устройству также будет удалено.\n\n"
    "Если на устройстве всё ещё есть доступ к подписке, то при "
    "автообновлении или ручном обновлении подписки через кнопку 🔄 "
    "оно снова появится в списке, а бот пришлёт уведомление о новом "
    "устройстве.\n\n"
    "Окончательно удалить устройство можно только двумя способами:\n\n"
    "1. Удалить подписку из приложения на самом устройстве, после чего "
    "удалить устройство в боте.\n"
    "2. Перевыпустить подписку.\n\n"
    "Для перевыпуска используйте кнопку ♻️ Перевыпустить подписку."
)

DELETE_ALL_CONFIRM = (
    "Удалить <b>все</b> устройства подписки «{title}»?\n"
    "Устройств: {count}.\n\n"
    "Все клиенты потеряют доступ и должны будут войти заново."
)

DELETE_DEVICE_DONE = "✅ Устройство удалено."

DELETE_ALL_DONE = "✅ Удалены все устройства: {count}."

DELETE_FAILED = "Не удалось удалить. Попробуйте позже."

ACTION_CANCELLED = "Отменено."

CONFIRM_EXPIRED = "Подтверждение устарело. Откройте раздел заново."

# --- Перевыпуск ---

REISSUE_PICK_TEXT = "Выберите подписку для перевыпуска:"

REISSUE_CONFIRM = (
    "⚠️ Перевыпустить подписку?\n\n"
    "Старая ссылка подписки перестанет работать.\n"
    "Все ранее привязанные устройства будут удалены из базы VPN.\n"
    "На всех устройствах нужно будет обновить или заново импортировать "
    "подписку.\n\n"
    "Будет перевыпущена подписка:\n"
    "1. {title}\n\n"
    "Продолжить?"
)

REISSUE_DONE = (
    "✅ Подписка перевыпущена. Старая ссылка больше не работает — "
    "импортируйте новую на всех устройствах."
)

REISSUE_FAILED = "Не удалось перевыпустить подписку. Попробуйте позже."

REISSUE_DISABLED = "Перевыпуск временно отключён. Обратитесь к администратору."

# --- Серверы ---

SERVERS_AVAILABLE_TITLE = "🟢 <b>Доступны</b>"

SERVERS_UNAVAILABLE_TITLE = "🔴 <b>Недоступны</b>"

SERVER_AVAILABLE_LINE = "• {name} — пользователей онлайн: {online}"

SERVER_UNAVAILABLE_LINE = "• {name}"

SERVER_UNAVAILABLE_REASON = "• {name} — {reason}"

SERVER_REASON_DISABLED = "отключён"

SERVER_REASON_NO_DATA = "нет данных от панели"

SERVERS_ONLINE_TOTAL = "Онлайн всего: {total}"

SERVERS_LOAD_TITLE = "<b>Фактическая нагрузка, Мбит/с</b>"

SERVERS_LOAD_TOTAL = "Итого"

SERVERS_LOAD_PENDING = "Нода не отдаёт статистику интерфейса, скорость недоступна."

SERVERS_UPDATED = "Обновлено: {updated}"

SERVERS_STALE_NOTE = "⚠️ Панель не ответила: показаны данные предыдущего опроса."

SERVERS_UNAVAILABLE = "Не удалось получить список серверов. Попробуйте позже."

SERVERS_NOT_CONFIGURED = (
    "Карта серверов не настроена: заполните REMNAWAVE_NODE_MAP в .env."
)

# --- Фоновые уведомления ---

NEW_DEVICE_NOTICE = (
    "<b>Новое устройство</b>\n\n"
    "Подписка: «{title}»\n"
    "Устройство: {name}\n"
    "IP: {ip}\n\n"
    "Если это были не вы, смените ключи в разделе «Перевыпуск подписки»."
)

EXPIRY_REMINDER = (
    "<b>Подписка заканчивается</b>\n\n"
    "«{title}» действует до {date} (осталось {days} дн.).\n"
    "Продлите подписку, чтобы не потерять доступ."
)

TRAFFIC_REMINDER = (
    "<b>Трафик почти исчерпан</b>\n\n"
    "«{title}»: {percent}% ({used} из {limit}).\n"
    "Когда лимит закончится, доступ приостановится."
)

NODE_DOWN_ADMIN = "🔴 <b>Сервер недоступен</b>\n\n{name}\nПроверок подряд: {checks}."

NODE_UP_ADMIN = "🟢 <b>Сервер снова доступен</b>\n\n{name}"
