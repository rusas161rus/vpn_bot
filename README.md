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
| ♻️ Перевыпуск подписки | полностью перевыпускает: новая ссылка и ключи, устройства удаляются |
| 🎁 Моя скидка | показывает скидку из личного кабинета (когда он появится) |
| 🌍 Доступные сервера | состояние нод, онлайн и нагрузка; только для привязанных подписок |
| 🪪 Мой Telegram ID | ваш ID в Telegram |

Если у пользователя несколько подписок, бот сначала предлагает выбрать нужную —
как в старом боте.

**Фоновые задачи** (работают без участия пользователя):

- напоминание о конце подписки за 7, 3 и 1 день;
- напоминание при расходе 80% и 95% трафика;
- уведомление о новом устройстве (HWID), один раз на устройство;
- алерт администратору, если сервер недоступен 3 проверки подряд, и когда он вернулся;
- кэш подписок обновляется из панели каждые 30 минут.

**Доступ.** Только для тех, чей Telegram ID привязан к подписке в Remnawave.
Без подписки бот показывает единственную кнопку «🪪 Мой Telegram ID» и
предлагает прислать ID менеджеру; «Доступные сервера» тоже закрыты.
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
    "uuid": "replace-with-remnawave-node-uuid",
    "name": "🇷🇺 Москва — основной сервер"
  },
  "vps-ams-1": {
    "uuid": "replace-with-remnawave-node-uuid",
    "name": "🇳🇱 Нидерланды"
  }
}'
```

- `uuid` — UUID ноды в Remnawave (не путать с ID);
- `name` — то, что увидит пользователь: кириллица, пробелы и эмодзи разрешены;
- порядок строк = порядок серверов в боте;
- формат читаемый: переносы строк внутри одинарных кавычек допустимы.
  Если Compose на вашей версии откажется разбирать такой `.env`, сверните
  JSON в одну строку — бот понимает оба варианта;
- пустое значение `{}` допустимо: бот запустится, раздел серверов скажет,
  что карта не настроена.

### Остальное — обычно по умолчанию

| Группа | Переменные | Смысл |
|---|---|---|
| Telegram | `TELEGRAM_PROXY_URL` | SOCKS-прокси, если Telegram недоступен напрямую; пусто — прямое подключение |
| База | `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_SSLMODE`, `DB_MIN_POOL`, `DB_MAX_POOL` | подключение; внутри compose `DB_HOST=postgres`, `DB_SSLMODE=disable` |
| Remnawave | `REMNAWAVE_VERIFY_TLS`, `REMNAWAVE_GET_MAX_ATTEMPTS`, `REMNAWAVE_RETRY_BASE_SECONDS`, `REMNAWAVE_MAX_PAGES` | проверка TLS и повторы чтения |
| Доступ | `REQUIRE_ACTIVE_SUBSCRIPTION`, `ALLOW_USER_REISSUE` | требовать `ACTIVE`; разрешать перевыпуск пользователю |
| Уведомления | `NEW_DEVICE_NOTIFICATIONS_ENABLED`, `NEW_DEVICE_CHECK_INTERVAL_SECONDS`, `REMINDERS_ENABLED`, `REMINDER_CHECK_INTERVAL_SECONDS`, `SUBSCRIPTION_EXPIRY_REMINDER_DAYS`, `TRAFFIC_USAGE_REMINDER_PERCENT`, `SUBSCRIPTIONS_SYNC_INTERVAL_SECONDS`, `DEVICE_MONITOR_BATCH_SIZE` | что и как часто проверять |
| Ноды | `NODE_MONITOR_ENABLED`, `NODE_MONITOR_INTERVAL_SECONDS`, `NODE_DOWN_THRESHOLD_CHECKS`, `NODES_CACHE_TTL_SECONDS` | мониторинг доступности и кэш списка |
| Очередь | `OUTBOX_MAX_ATTEMPTS`, `OUTBOX_RETRY_BASE_SECONDS`, `OUTBOX_BATCH_SIZE` | повторы доставки сообщений |
| Хранение | `AUDIT_RETENTION_DAYS`, `OUTBOX_RETENTION_DAYS` | сколько дней держать журнал и доставленную очередь; очистка раз в час |
| Прочее | `LOG_LEVEL`, `TZ` | уровень логов; `TZ` задаёт часовой пояс контейнера и время в логах |

### Зарезервировано на будущее

Эти переменные уже читаются, но пока ни на что не влияют — задел на следующие
этапы:

| Переменная | Появится с |
|---|---|
| `WEB_API_URL`, `WEB_API_TOKEN`, `WEB_API_TIMEOUT_SECONDS`, `WEB_API_CACHE_TTL_SECONDS` | личным кабинетом со скидками |
| `WEB_APP_BASE_URL` | кнопкой входа в кабинет |
| `MONITORING_ENABLED` | алертами по скорости через Grafana/VictoriaMetrics |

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

На сервере нужны только два файла — `docker-compose.yml` и `.env`. Код бота
живёт в образе, который собирает CI. Ниже боевые примеры: скопировать,
заменить помеченные значения, запустить.

### `docker-compose.yml`

Эталон лежит в [deploy/docker-compose.yml](deploy/docker-compose.yml) —
можно копировать как есть.

```yaml
name: vpn-bot

x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"

services:
  postgres:
    # PostgreSQL 18: путь данных включает мажорную версию (см. volumes ниже).
    image: postgres:18-alpine
    container_name: vpn-bot-db
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${DB_NAME:-vpn_bot}
      POSTGRES_USER: ${DB_USER:-vpn_bot}
      POSTGRES_PASSWORD: ${DB_PASSWORD:?Заполните DB_PASSWORD в .env}
    volumes:
      # В образе 18+ PGDATA=/var/lib/postgresql/18/docker, а VOLUME объявлен
      # на /var/lib/postgresql. Монтировать нужно именно его: при монтировании
      # в /var/lib/postgresql/data данные уйдут в анонимный том и пропадут
      # при пересоздании контейнера.
      - pgdata:/var/lib/postgresql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 10s
    logging: *default-logging

  bot:
    image: ${BOT_IMAGE:-ghcr.io/rusas161rus/vpn-bot:latest}
    container_name: vpn-bot
    restart: unless-stopped
    depends_on:
      postgres:
        condition: service_healthy
    volumes:
      - ${ENV_FILE:-./.env}:/app/.env:ro
    environment:
      DB_HOST: postgres
      DB_PORT: "5432"
      DB_NAME: ${DB_NAME:-vpn_bot}
      DB_USER: ${DB_USER:-vpn_bot}
      DB_PASSWORD: ${DB_PASSWORD:?Заполните DB_PASSWORD в .env}
      DB_SSLMODE: disable
    read_only: true
    tmpfs:
      - /tmp:size=16m
    security_opt:
      - no-new-privileges:true
    mem_limit: 256m
    cpus: 0.50
    pids_limit: 128
    healthcheck:
      test: ["CMD", "python", "-m", "app.healthcheck"]
      interval: 60s
      timeout: 10s
      retries: 3
      start_period: 30s
    logging: *default-logging

volumes:
  pgdata:
    name: vpn-bot-pgdata

networks:
  default:
    name: vpn-bot-net
```

### `.env`

Полный рабочий пример. Значения, которые нужно заменить, помечены
`замените`. Базовая точка — [deploy/.env.example](deploy/.env.example).

```dotenv
# --- Образ ---
BOT_IMAGE=ghcr.io/rusas161rus/vpn-bot:latest
ENV_FILE=./.env

# --- Telegram ---
TELEGRAM_BOT_TOKEN=123456789:AAH-пример-замените-на-токен-бота
TELEGRAM_ADMIN_CHAT_ID=123456789
ADMIN_TELEGRAM_IDS=123456789
TELEGRAM_PROXY_URL=

# --- PostgreSQL ---
DB_NAME=vpn_bot
DB_USER=vpn_bot
DB_PASSWORD=VpnBot-2026-замените
DB_MIN_POOL=1
DB_MAX_POOL=10
# DB_HOST, DB_PORT, DB_SSLMODE задаёт compose: postgres:5432, disable

# --- Remnawave ---
REMNAWAVE_BASE_URL=https://panel.example.com
REMNAWAVE_API_TOKEN=rw_api_замените_на_сервисный_токен
REMNAWAVE_VERIFY_TLS=true
REMNAWAVE_GET_MAX_ATTEMPTS=3
REMNAWAVE_RETRY_BASE_SECONDS=0.5
REMNAWAVE_MAX_PAGES=100

# формат читаемый: переносы строк внутри кавычек допустимы
REMNAWAVE_NODE_MAP='{
  "vps-ams-1": {
    "uuid": "replace-with-remnawave-node-uuid",
    "name": "🇳🇱 Нидерланды"
  },
  "vps-isp-1": {
    "uuid": "replace-with-remnawave-node-uuid",
    "name": "🇪🇸 Испания"
  }
}'

# --- Доступ ---
REQUIRE_ACTIVE_SUBSCRIPTION=true
ALLOW_USER_REISSUE=true
WEB_APP_BASE_URL=

# --- Скидки: появятся вместе с личным кабинетом ---
WEB_API_URL=
WEB_API_TOKEN=
WEB_API_TIMEOUT_SECONDS=5
WEB_API_CACHE_TTL_SECONDS=60

# --- Уведомления и напоминания ---
NEW_DEVICE_NOTIFICATIONS_ENABLED=true
NEW_DEVICE_CHECK_INTERVAL_SECONDS=300
REMINDERS_ENABLED=true
REMINDER_CHECK_INTERVAL_SECONDS=21600
SUBSCRIPTION_EXPIRY_REMINDER_DAYS=7,3,1
TRAFFIC_USAGE_REMINDER_PERCENT=80,95
SUBSCRIPTIONS_SYNC_INTERVAL_SECONDS=1800
DEVICE_MONITOR_BATCH_SIZE=250

# --- Доступность нод ---
NODE_MONITOR_ENABLED=true
NODE_MONITOR_INTERVAL_SECONDS=60
NODE_DOWN_THRESHOLD_CHECKS=3
NODES_CACHE_TTL_SECONDS=30

# --- Очередь ---
OUTBOX_MAX_ATTEMPTS=8
OUTBOX_RETRY_BASE_SECONDS=15
OUTBOX_BATCH_SIZE=20

# --- Хранение и мониторинг ---
AUDIT_RETENTION_DAYS=30
OUTBOX_RETENTION_DAYS=30
MONITORING_ENABLED=false

# --- Прочее ---
LOG_LEVEL=INFO
TZ=Europe/Moscow
```

### Что заменить перед запуском

| Переменная | Откуда взять |
|---|---|
| `TELEGRAM_BOT_TOKEN` | [@BotFather](https://t.me/BotFather) → `/newbot` |
| `TELEGRAM_ADMIN_CHAT_ID` | ваш ID: написать боту `/id` или узнать у [@userinfobot](https://t.me/userinfobot) |
| `ADMIN_TELEGRAM_IDS` | ID администраторов через запятую |
| `DB_PASSWORD` | придумать; менять только вместе с томом (см. `deploy/README.md`) |
| `REMNAWAVE_BASE_URL` | адрес панели, без слэша на конце |
| `REMNAWAVE_API_TOKEN` | Remnawave → API Tokens, сервисный токен |
| `REMNAWAVE_NODE_MAP` | UUID нод из Remnawave → Nodes |

### Проверка и запуск

```bash
chmod 600 .env                  # на сервере: только владелец читает секреты
docker compose config > /dev/null   # проверить подстановку переменных
docker compose up -d
docker compose ps               # postgres healthy, bot running
docker compose logs -f bot
```

В логах должно быть:

```
INFO Применена миграция 0001_core.sql
INFO PostgreSQL подключён: postgres:5432/vpn_bot
INFO Кэш подписок обновлён: 3120
INFO Бот запущен, получаю обновления
```

### Обновление и откат

```bash
docker compose pull && docker compose up -d           # новая версия
BOT_IMAGE=ghcr.io/rusas161rus/vpn-bot:sha-a1b2c3d docker compose up -d   # откат
```

Полный runbook — запуск, бэкап базы, смена пароля, типовые ошибки —
в [deploy/README.md](deploy/README.md).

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
- бот работает только в личных чатах: сообщения и кнопки из групп полностью
  игнорируются.

## Безопасность

- `.env` в `.gitignore`; секреты живут только на сервере;
- удаление устройств и перевыпуск требуют одноразового токена и повторной
  проверки владения подпиской;
- API-токены и ссылки подписок не пишутся в логи;
- контейнер работает от непривилегированного пользователя с read-only rootfs.
