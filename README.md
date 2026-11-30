# vpn_bot

Telegram-бот для VPN-сервиса на панели **Remnawave**. Показывает подписку и
устройства, перевыпускает ключи, следит за сроком и трафиком, присылает
уведомления о новых устройствах и упавших серверах.

Работает автономно: своя PostgreSQL, никаких зависимостей от других сервисов,
кроме API Remnawave. Разворачивается одним `docker compose up -d` — см.
[deploy/README.md](deploy/README.md).

## Что умеет

| Раздел | Что делает |
|---|---|
| 🔗 Моя подписка | ссылка, статус, срок, израсходованный трафик |
| 📱 Мои устройства | список HWID с IP и датами, примечания, удаление одного или всех |
| ♻️ Перевыпуск подписки | меняет ключи, сохраняя ссылку и короткий UUID |
| 🎁 Моя скидка | показывает скидку из личного кабинета (когда он появится) |
| 🌍 Доступные сервера | состояние нод, онлайн и нагрузка |
| 🪪 Мой Telegram ID | ваш ID, не чаще раза в 5 минут |

Если у пользователя несколько подписок, бот сначала предлагает выбрать нужную —
как в старом боте.

**Фоновые задачи** (работают без участия пользователя):

- напоминание о конце подписки за 7, 3 и 1 день;
- напоминание при расходе 80% и 95% трафика;
- уведомление о новом устройстве (HWID), один раз на устройство;
- алерт администратору, если сервер недоступен 3 проверки подряд, и когда он вернулся;
- кэш подписок обновляется из панели каждые 30 минут.

**Доступ.** Только для тех, чей Telegram ID привязан к подписке в Remnawave.
Устройства и перевыпуск — только при статусе `ACTIVE`. Просмотр карточки
подписки и скидки доступен и после окончания срока.

## Как устроено

- **Remnawave — источник истины** по подпискам, срокам, трафику и устройствам.
  Бот ничего не дублирует, кроме кэша для фоновых задач.
- **Своя база** хранит только то, чего нет в панели: пользователей бота,
  примечания к устройствам, снимок HWID, очередь сообщений, аудит и лимиты.
- **Фоновые сообщения идут через очередь** в PostgreSQL, поэтому падение
  Telegram или перезапуск бота не теряет уведомление.
- **Таблицы создаются сами** при первом запуске: миграции из
  `bot/app/modules/migrations/` применяются под блокировкой PostgreSQL.

## Быстрый старт на машине

### Вариант 1 — Docker Compose (как на сервере)

Нужен только Docker с плагином Compose:

```bash
cd deploy
cp .env.example .env      # заполнить
docker compose up -d
docker compose logs -f bot
```

Подробности, обновление и бэкапы — [deploy/README.md](deploy/README.md).

### Вариант 2 — локально, Python 3.12 + PostgreSQL

**1. База.** Создайте пользователя и пустую базу (таблицы появятся сами):

```sql
CREATE USER vpn_bot WITH PASSWORD 'надёжный-пароль';
CREATE DATABASE vpn_bot OWNER vpn_bot;
```

**2. Окружение и зависимости** (из корня проекта):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r bot\requirements.txt
```

**3. Настройки:**

```powershell
cd bot
Copy-Item .env.example .env
notepad .env
```

Минимум, что нужно заполнить — в разделе [«Что заполнить в .env»](#что-заполнить-в-env).

**4. Запуск** (важно запускать из каталога `bot/` — там лежит `.env`):

```powershell
cd bot
E:\deepseek\vpn_bot\.venv\Scripts\python.exe -m app.main
```

Ожидаемые строки:

```
INFO Применена миграция 0001_core.sql
...
INFO PostgreSQL подключён: 127.0.0.1:5432/vpn_bot
INFO Бот запущен, получаю обновления
```

В Telegram: `/start`. Остановка — `Ctrl+C`.

## Что заполнить в .env

Файл — `bot/.env` (локально) или `.env` рядом с `docker-compose.yml` (сервер).
Шаблоны: [bot/.env.example](bot/.env.example) и [deploy/.env.example](deploy/.env.example).

### Обязательно

| Переменная | Что это |
|---|---|
| `TELEGRAM_BOT_TOKEN` | токен бота от [@BotFather](https://t.me/BotFather) |
| `REMNAWAVE_BASE_URL` | адрес панели, например `https://panel.example.com` |
| `REMNAWAVE_API_TOKEN` | сервисный API-токен панели |
| `DB_PASSWORD` | пароль пользователя PostgreSQL |

Без этих четырёх значений бот не запустится.

### Настоятельно рекомендуется

| Переменная | Что это |
|---|---|
| `REMNAWAVE_NODE_MAP` | карта нод: техническая метка → UUID и отображаемое имя |
| `TELEGRAM_ADMIN_CHAT_ID` | ваш Telegram ID — сюда приходят алерты о серверах |
| `ADMIN_TELEGRAM_IDS` | ID администраторов через запятую: они обходят проверку статуса подписки |

### Карта нод

```dotenv
REMNAWAVE_NODE_MAP='{
  "vps-msk-1": {
    "uuid": "7cf6bd05-bcd8-406b-85d8-9b1af845d380",
    "name": "🇷🇺 Москва — основной сервер"
  },
  "vps-ams-1": {
    "uuid": "0763b035-4b7b-4cfa-a32d-c09497497847",
    "name": "🇳🇱 Нидерланды"
  }
}'
```

- `uuid` — UUID ноды в Remnawave (не путать с ID);
- `name` — то, что увидит пользователь: кириллица, пробелы и эмодзи разрешены;
- порядок строк = порядок серверов в боте;
- в `.env` для `docker compose` пишите JSON **одной строкой** — так его
  гарантированно прочитают и Compose, и бот;
- пустое значение `{}` допустимо: бот запустится, раздел серверов скажет,
  что карта не настроена.

### Остальное — обычно по умолчанию

| Группа | Переменные | Смысл |
|---|---|---|
| Telegram | `TELEGRAM_PROXY_URL`, `TELEGRAM_ID_COOLDOWN_SECONDS` | SOCKS-прокси, если Telegram недоступен напрямую; кулдаун «Мой ID» (300 с) |
| База | `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_SSLMODE`, `DB_MIN_POOL`, `DB_MAX_POOL` | подключение; внутри compose `DB_HOST=postgres`, `DB_SSLMODE=disable` |
| Remnawave | `REMNAWAVE_VERIFY_TLS`, `REMNAWAVE_GET_MAX_ATTEMPTS`, `REMNAWAVE_RETRY_BASE_SECONDS`, `REMNAWAVE_MAX_PAGES` | проверка TLS и повторы чтения |
| Доступ | `REQUIRE_ACTIVE_SUBSCRIPTION`, `ALLOW_USER_REISSUE` | требовать `ACTIVE`; разрешать перевыпуск пользователю |
| Уведомления | `NEW_DEVICE_NOTIFICATIONS_ENABLED`, `NEW_DEVICE_CHECK_INTERVAL_SECONDS`, `REMINDERS_ENABLED`, `REMINDER_CHECK_INTERVAL_SECONDS`, `SUBSCRIPTION_EXPIRY_REMINDER_DAYS`, `TRAFFIC_USAGE_REMINDER_PERCENT`, `SUBSCRIPTIONS_SYNC_INTERVAL_SECONDS`, `DEVICE_MONITOR_BATCH_SIZE` | что и как часто проверять |
| Ноды | `NODE_MONITOR_ENABLED`, `NODE_MONITOR_INTERVAL_SECONDS`, `NODE_DOWN_THRESHOLD_CHECKS`, `NODES_CACHE_TTL_SECONDS` | мониторинг доступности и кэш списка |
| Очередь | `OUTBOX_MAX_ATTEMPTS`, `OUTBOX_RETRY_BASE_SECONDS`, `OUTBOX_BATCH_SIZE` | повторы доставки сообщений |
| Прочее | `LOG_LEVEL`, `TZ` | уровень логов и часовой пояс |

### Зарезервировано на будущее

Эти переменные уже читаются, но пока ни на что не влияют — задел на следующие
этапы:

| Переменная | Появится с |
|---|---|
| `WEB_API_URL`, `WEB_API_TOKEN`, `WEB_API_TIMEOUT_SECONDS`, `WEB_API_CACHE_TTL_SECONDS` | личным кабинетом со скидками |
| `WEB_APP_BASE_URL`, `SUPPORT_EMAIL` | кнопкой входа в кабинет и контактом поддержки |
| `MONITORING_ENABLED` | алертами по скорости через Grafana/VictoriaMetrics |
| `AUDIT_RETENTION_DAYS`, `OUTBOX_RETENTION_DAYS`, `REMNAWAVE_USERS_CACHE_TTL_SECONDS` | очисткой старых записей и кэшем пользователей |

### Минимальный `.env` для локального запуска

```dotenv
TELEGRAM_BOT_TOKEN=123456789:AA...
TELEGRAM_ADMIN_CHAT_ID=123456789
ADMIN_TELEGRAM_IDS=123456789
DB_PASSWORD=надёжный-пароль
REMNAWAVE_BASE_URL=https://panel.example.com
REMNAWAVE_API_TOKEN=...
REMNAWAVE_NODE_MAP='{}'
```

## Проверки перед коммитом

```powershell
ruff check bot
ruff format --check bot
pytest -q
cd bot; mypy app; cd ..
```

Тесты не требуют ни сети, ни базы. То же самое выполняет CI на GitHub.

## Развёртывание

Код живёт в образе, на сервере только два файла — `docker-compose.yml` и `.env`:

```bash
docker compose up -d                     # первый запуск
docker compose pull && docker compose up -d   # обновление
```

Подробности, откат, бэкап базы и типовые ошибки — [deploy/README.md](deploy/README.md).

## Структура

```
bot/                 бот: app/, тесты, Dockerfile
deploy/              compose для сервера, пример .env, runbook
docs/PLAN.md         план развития
.github/workflows/   CI: линтер, типы, тесты, публикация образа
```

Внутри `bot/app/`:

- `handlers/` — Telegram-сценарии, по одному на раздел;
- `modules/` — БД, клиент Remnawave, форматирование, фоновые сервисы;
- `config.py` — единственное место чтения `.env`;
- `messages.py` — все тексты, `keyboards.py` — все кнопки.

## Ограничения текущей версии

- нет алертов по скорости (>50 Мбит) — появится вместе с Grafana/VictoriaMetrics;
- нет ИИ-ассистента;
- раздел «Моя скидка» отвечает «скоро» до запуска личного кабинета;
- очистка старых записей (retention) заявлена в `.env`, но ещё не включена;
- бот работает только в личных чатах, группы не поддерживаются.

## Безопасность

- `.env` в `.gitignore`; секреты живут только на сервере;
- удаление устройств и перевыпуск требуют одноразового токена и повторной
  проверки владения подпиской;
- API-токены и ссылки подписок не пишутся в логи;
- контейнер работает от непривилегированного пользователя с read-only rootfs.
