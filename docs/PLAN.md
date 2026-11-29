# План новой сборки vpn_bot

Статус: черновик v0.1 от 2026-11-30. Обновляется по мере роста проекта.

## 1. Что строим

Три независимых сервиса, два физических сервера.

| Сервис | Где | Назначение | Готовность |
|---|---|---|---|
| **bot** | сервер A (отдельный) | Telegram-бот: подписка, устройства, перевыпуск, скидки, серверы, напоминания, алерты | MVP первым |
| **web** | сервер B | Личный кабинет + админка (FastAPI + Jinja2 + HTMX) | после MVP бота |
| **grafana** | сервер B | Мониторинг: доступность, скорость, алермы | позже |

Сервер B дополнительно держит PostgreSQL, VictoriaMetrics/Prometheus, экспортёры.

```
        Telegram
            │
   ┌────────▼─────────┐         ┌──────────────────────────┐
   │  Сервер A        │         │  Сервер B                │
   │  bot (aiogram)   │◄───────►│  PostgreSQL              │
   │  планировщик     │  TLS    │  web (FastAPI+HTMX)      │
   │  алерты/outbox   │  или    │  Grafana (позже)         │
   └────────┬─────────┘  приват│  VictoriaMetrics (позже) │
            │                  └────────┬─────────────────┘
            │  HTTPS                    │ scrape
            ▼                           ▼
     Remnawave API              Xray-exporter на нодах
     (панель VPN)
```

Правила связи:
- источник истины по подпискам и устройствам — **Remnawave**; БД хранит только то,
  чего в панели нет (аккаунты, заметки, скидки, снимки устройств, аудит, очередь);
- бот **никогда** не ходит в Grafana напрямую в MVP (Grafana выключена);
- веб-приложение **не** вызывает Remnawave от лица пользователя — только свои сервисы;
- БД слушает только приватный интерфейс (WireGuard или приватная сеть провайдера),
  `pg_hba` разрешает только известные IP, пароль длинный, `sslmode=require`.

## 2. Репозиторий

Монорепо `vpn_bot` (GitHub), три образа собираются из одного коммита.

```
vpn_bot/
├─ .github/workflows/
│  ├─ ci.yml                 lint + mypy + тесты + сборка образов
│  ├─ deploy-bot.yml         деплой бота на сервер A
│  └─ deploy-web.yml         деплой web на сервер B
├─ bot/
│  ├─ app/
│  │  ├─ main.py             точка входа: Bot + Dispatcher + polling
│  │  ├─ config.py           Settings из .env (pydantic-settings)
│  │  ├─ handlers/           telegram-сценарии
│  │  ├─ services/           бизнес-логика: подписки, устройства, алерты
│  │  ├─ keyboards/          клавиатуры
│  │  ├─ texts/              все пользовательские тексты
│  │  └─ middleware.py       доступ, антифлуд, логирование
│  ├─ tests/
│  ├─ requirements.txt
│  ├─ .env.example
│  └─ Dockerfile
├─ web/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ config.py
│  │  ├─ routes/             auth, dashboard, devices, servers, admin, chat
│  │  ├─ services/
│  │  ├─ templates/          Jinja2
│  │  └─ static/             css, js, логотип
│  ├─ tests/
│  ├─ requirements.txt
│  ├─ .env.example
│  └─ Dockerfile
├─ shared/
│  ├─ vpn_shared/
│  │  ├─ db.py               пул asyncpg, запуск миграций под advisory lock
│  │  ├─ repositories/       SQL-запросы по таблицам
│  │  ├─ migrations/         0001_init.sql, 0002_....sql
│  │  ├─ remnawave.py        клиент панели (общий для bot и web)
│  │  ├─ security.py         хеширование паролей, токены
│  │  ├─ logging.py
│  │  └─ models.py           pydantic-модели
│  ├─ tests/
│  ├─ pyproject.toml
│  └─ Dockerfile             не нужен: shared копируется в оба образа
├─ deploy/
│  ├─ bot/docker-compose.yml
│  ├─ web/docker-compose.yml
│  └─ README.md              что где лежит на серверах
├─ docs/
│  ├─ PLAN.md                этот файл
│  ├─ SCHEMA.md              описание таблиц
│  └─ RUNBOOK.md             эксплуатация: деплой, откат, бэкапы
├─ pyproject.toml            общие настройки ruff/mypy/pytest
└─ README.md
```

Оба образа собираются из корня репозитория, чтобы получить `shared/`:

```dockerfile
# bot/Dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY bot/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared /app/shared
COPY bot/app /app/app
ENV PYTHONPATH=/app
CMD ["python", "-m", "app.main"]
```

`shared` — обычный пакет в `PYTHONPATH`, без публикации в PyPI и без editable-установки:
так проще отлаживать и не нужно версионировать внутреннюю библиотеку.

## 3. Технологии

| Слой | Выбор | Почему |
|---|---|---|
| Язык | Python 3.13 | актуальный, совпадает с базовым ботом |
| Бот | aiogram 3.x | проверено в `vpn_bot_1` |
| Конфиг | pydantic-settings | валидация `.env`, понятные ошибки, без ручного парсинга |
| БД | PostgreSQL 17 + asyncpg, **сырой SQL** | как в базовом боте; меньше магии, проще отлаживать |
| Миграции | нумерованные `.sql` + раннер с `pg_advisory_lock` | автоматическое создание таблиц при старте, безопасно при двух сервисах |
| Веб | FastAPI + Jinja2 + HTMX + Pico.css | один язык, минимум JS, быстрый старт |
| Пароли | argon2 (`argon2-cffi`) | современный стандарт |
| Логи | structlog или stdlib `logging` + JSON | совместимо с Grafana Loki позже |
| Тесты | pytest + pytest-asyncio | стандарт |
| Линт/типы | ruff + mypy | как в CI базового бота |
| Зависимости | `uv` + `requirements.txt` | быстрый, работает на Windows, воспроизводимо |

Правило: **сначала тест на чистую функцию, потом обработчик**. Бизнес-логика не
должна жить в handlers — она живёт в `services/` и покрывается тестами.

## 4. База данных

Одна база `vpn`, один владелец миграций — `shared/vpn_shared/db.py`.

### Как создаются таблицы

1. При старте **любого** сервиса (бот или web) вызывается `run_migrations()`.
2. Функция берёт `pg_advisory_lock(4815162342)` — второй процесс ждёт.
3. Читает `schema_migrations`, применяет отсутствующие `NNNN_*.sql` по порядку.
4. Каждый файл применяется в транзакции; ошибка → откат и падение сервиса.
5. `docker compose up` создаёт таблицы без ручных действий.

### MVP-схема (бот)

Владелец данных в скобках. Все `timestamptz`, деньги `numeric(12,2)`.

```
users            telegram_id PK, username, first_name, last_name,
                 created_at, last_seen_at
accounts         id PK, telegram_id UNIQUE, login UNIQUE, email, password_hash,
                 role ('user'|'admin'), status, created_at, updated_at, last_login_at
                 -- аккаунт веб-кабинета; создаётся ботом при регистрации
admins           account_id PK, added_by, created_at
device_notes     telegram_id, remnawave_user_id, hwid, note, created_at, updated_at
discounts        telegram_id PK, referrals, base_price, percent_per_referral,
                 max_discount_percent, status ('active'|'used'|'cancelled'),
                 note, updated_by, created_at, updated_at
discount_events  id PK, telegram_id, kind, referrals_delta, actor_id, details, created_at
known_devices    remnawave_user_id, hwid, telegram_id, first_seen_at, last_seen_at,
                 active, missing_checks, notified_at
device_monitor_state  singleton PK, baseline_completed_at
notification_outbox   id PK, created_at, next_attempt_at, sent_at, type, chat_id,
                      message_text, parse_mode, reply_markup, cooldown_key,
                      status, attempts, max_attempts, last_error
reminder_deliveries   reminder_key PK, telegram_id, reminder_type, created_at
traffic_reminder_state remnawave_user_id PK, last_used_bytes, cycle, updated_at
pending_actions  token PK, telegram_id, action, payload, expires_at, consumed_at
pending_inputs   telegram_id PK, input_type, payload, expires_at
allowed_groups   chat_id PK, title, added_by, is_active, added_at
feature_flags    feature PK, enabled, updated_by, updated_at
audit_events     id PK, created_at, actor_telegram_id, action, status, details
node_status      node_label, checked_at, up, latency_ms, PRIMARY KEY(node_label, checked_at)
```

### Позже (web/админка и биллинг)

```
support_threads, support_messages      чат с админом
discount_usage                         история применения скидки (связь с оплатой)
hosting_providers, hosting_services    хостинги, срок, стоимость
hosting_payments                       платежи по хостингам, напоминания
cash_operations                        касса: приход/расход, категории
payments                               платежи клиентов (платёжная система)
web_sessions                           серверные сессии кабинета
```

Решения:
- `remnawave_user_id` — **числовой** `userId` Remnawave 3.x (не UUID);
- удаление устройства чистит `known_devices`, `device_notes` и уникальный ключ
  уведомления — повторное появление HWID снова даёт уведомление;
- `notification_outbox` — единственная точка отправки «фоновых» сообщений, чтобы
  не терять их при недоступном Telegram;
- суммы в `numeric`, не `float`.

## 5. Конфигурация (.env)

Три независимых файла: `bot/.env`, `web/.env`, `deploy/*/.env` (для compose).
Правило: **пустое значение = функция выключена**, а не ошибка запуска.
Секреты — только на серверах, в Git не попадают.

`bot/.env` (MVP):

```dotenv
# --- обязательное ---
TELEGRAM_BOT_TOKEN=
TELEGRAM_ADMIN_CHAT_ID=
ADMIN_TELEGRAM_IDS=
DB_HOST=
DB_PORT=5432
DB_NAME=vpn
DB_USER=vpn_bot
DB_PASSWORD=
DB_SSLMODE=require

# --- Remnawave ---
REMNAWAVE_BASE_URL=
REMNAWAVE_API_TOKEN=
REMNAWAVE_VERIFY_TLS=true
REMNAWAVE_SUB_URL_TEMPLATE=

# --- Серверы и доступность (без Grafana) ---
SERVER_STATUS_ENABLED=true
SERVER_STATUS_INTERVAL_SECONDS=300
SERVER_STATUS_TCP_PORT=443
SERVER_DOWN_ALERTS_ENABLED=true

# --- Скорость: в MVP выключено ---
# none | prometheus | grafana_webhook | both
SPEED_ALERT_SOURCE=none
ALERT_MIN_MBPS=50
ALERT_COOLDOWN_SECONDS=900
GRAFANA_WEBHOOK_SECRET=
PROMETHEUS_URL=
PROMETHEUS_QUERY=

# --- Поведение бота ---
SUPPORT_EMAIL=
WEB_APP_BASE_URL=
NEW_DEVICE_NOTIFICATIONS_ENABLED=true
REMINDERS_ENABLED=true
REMINDER_CHECK_INTERVAL_SECONDS=21600
SUBSCRIPTION_EXPIRY_REMINDER_DAYS=7,3,1
TRAFFIC_USAGE_REMINDER_PERCENT=95,80
LOYALTY_BASE_PRICE_RUB=1500
LOYALTY_PERCENT_PER_REFERRAL=10
LOYALTY_MAX_DISCOUNT_PERCENT=100
AUDIT_RETENTION_DAYS=30
OUTBOX_RETENTION_DAYS=30

# --- Прочее ---
TZ=Europe/Moscow
LOG_LEVEL=INFO
TELEGRAM_PROXY_URL=
```

`web/.env` (добавляется на этапе web):

```dotenv
DB_*                     # те же, что у бота
WEB_SECRET_KEY=          # подпись cookie/сессий
WEB_BASE_URL=            # https://cabinet.example.ru
SESSION_TTL_HOURS=168
REMNAWAVE_*              # только если web сам читает панель
GRAFANA_BASE_URL=        # опционально, пусто = графиков нет
```

## 6. Grafana: как жить без неё и как включить позже

Сейчас `SPEED_ALERT_SOURCE=none` — алертов по скорости нет, остальное работает.
Доступность серверов в MVP **не** зависит от Grafana:

- бот раз в `SERVER_STATUS_INTERVAL_SECONDS` получает список нод из Remnawave;
- проверяет TCP-порт каждой ноды (`SERVER_STATUS_TCP_PORT`);
- при переходе `up → down` пишет в `node_status` и ставит уведомление в outbox
  админу (и в кабинет, когда появится web);
- «доступные сервера и нагрузка» в боте на MVP: список нод + статус + число
  пользователей из Remnawave (нагрузка по CPU/сети — после Grafana).

Когда появится Grafana/VictoriaMetrics:

1. `SPEED_ALERT_SOURCE=prometheus` — бот сам опрашивает `PROMETHEUS_URL`
   запросом `PROMETHEUS_QUERY` и сравнивает с `ALERT_MIN_MBPS`;
2. либо `grafana_webhook` — Grafana Alerting шлёт `POST /grafana/webhook` с
   `X-Webhook-Secret` (как в `vpn_bot_1`);
3. `both` — оба источника, дедупликация по cooldown-ключу.

Код обоих источников нормализует событие в один внутренний формат
`SpeedAlert(node, remnawave_user_id, client_ip, mbps)` — обработчик уведомлений
один, источники взаимозаменяемы.

## 7. CI/CD

### CI (`ci.yml`) — на каждый push и PR

1. `ruff check` + `ruff format --check` по `bot/`, `web/`, `shared/`;
2. `mypy` по тем же путям;
3. `pytest` (unit; интеграционные — с сервисом `postgres:17` в job);
4. `pip-audit` по зависимостям;
5. `docker build` обоих образов (только на `main`, чтобы не тормозить PR).

Матрица не нужна: один Python. Кэш — `actions/cache` по `uv` и `pip`.

### CD — деплой

- Триггер: push в `main`, но **по путям**: изменения `bot/**` или `shared/**` →
  деплой бота; `web/**` или `shared/**` → деплой web.
- `workflow_run` после успешного CI (не деплоим красный коммит).
- Шаг 1: build + push в GHCR:
  `ghcr.io/<owner>/vpn_bot-bot:<git-sha>` и `:latest`.
- Шаг 2: SSH на сервер, `docker compose pull && docker compose up -d --remove-orphans`,
  затем проверка `curl /health`.
- Секреты GitHub: `SSH_HOST_BOT`, `SSH_USER_BOT`, `SSH_KEY_BOT`, `SSH_HOST_WEB`,
  `SSH_USER_WEB`, `SSH_KEY_WEB`. Образы — через `GITHUB_TOKEN` с `packages: write`.
- Environments `bot-prod` и `web-prod` с required reviewers (защита от случайного
  деплоя), `main` защищён: PR + зелёный CI.
- Откат: `docker compose up -d` с предыдущим тегом (`:sha`) — описано в RUNBOOK.

### Что живёт на серверах

```
Сервер A: /opt/vpn/bot/{docker-compose.yml,.env}
Сервер B: /opt/vpn/web/{docker-compose.yml,.env}
          /opt/vpn/infra/  (postgres, grafana, vm — отдельный compose)
```

`.env` на серверах не перезаписывается деплоем: workflow только тянет образ.

## 8. Дорожная карта

Каждый этап заканчивается работающим результатом и коммитом.

**Этап 0. Каркас (сейчас).** Репозиторий, структура папок, `pyproject.toml`,
`.gitignore`, `README`, локальный запуск бота, который отвечает на `/start`.
Результат: `python -m app.main` в `bot/` отвечает в Telegram.

**Этап 1. CI.** GitHub-репозиторий, `ci.yml` (ruff+mypy+pytest), защита `main`,
зелёный badge.

**Этап 2. Ядро бота.** `config.py`, подключение к PostgreSQL, `shared/db.py` с
миграциями `0001_init.sql` (users, accounts, pending_*, audit, outbox), главное
меню, `/start`, `/id`, middleware доступа, логирование, обработка ошибок.
Результат: бот стартует, сам создаёт таблицы, знает пользователя.

**Этап 3. Remnawave и доступ.** Клиент панели в `shared/`, проверка Telegram ID,
статусы подписки, правило «только `ACTIVE`», сообщение о просрочке.

**Этап 4. Подписка и устройства.** «Моя подписка», «Мои устройства» (HWID, IP,
примечания), удаление одного/всех, «Перевыпуск» через одноразовый токен.

**Этап 5. Скидки и серверы.** «Моя скидка» (детерминированный расчёт + список
приглашённых), «Доступные сервера» (статус, число пользователей), `node_status`.

**Этап 6. Фон и уведомления.** outbox, напоминания о сроке и трафике, новые
устройства, недоступность сервера, retention-очистка.

**Этап 7. Регистрация и связь с кабинетом.** Запрос логина/пароля/почты,
создание `accounts`, ссылка в кабинет, `/reset`.

**Этап 8. Скорость.** Источники `prometheus`/`grafana_webhook` (включается
`.env`), админская кнопка смены ключей.

**Этап 9. Web-CI/CD и web-MVP.** `ci/deploy` для web, вход, устройства, трафик,
серверы, чат с админом.

**Этап 10. Админка.** Скидки, касса, хостинги, админы, мониторинг, списки
пользователей.

**Этап 11. Платежи.** Интеграция и проверка оплаты.

## 9. Соглашения кода

- Слои: `handlers/routes → services → repositories`. SQL только в `repositories`.
- Никаких глобальных переменных состояния: сервисы собираются в `AppServices`.
- Тексты сообщений — в `texts/`, не в логике.
- Все внешние вызовы — с таймаутом и ретраями; изменяющие запросы не ретраятся.
- Ошибки не глотаем: `logger.exception` + безопасный текст пользователю.
- Секреты не попадают в логи, метрики и тексты ошибок.
- Тесты: чистая логика — юнит; SQL — интеграционные с реальным Postgres.
- Каждый коммит проходит `ruff` и `mypy` локально (pre-commit позже).

## 10. Что нужно от вас

1. Сервер A и сервер B: ОС, есть ли Docker, есть ли домен для кабинета.
2. Как связаны серверы: WireGuard/приватная сеть или публичный IP с TLS.
3. Репозиторий на GitHub: имя (`vpn_bot`), приватный или публичный.
4. Кто владелец Remnawave и есть ли сервисный API-токен для бота.

## 11. Открытые вопросы

- Отметка «скидка использована»: вручную админом или автоматически при оплате?
- «Друзья» и шеринг статистики — оставляем на поздние этапы или убираем?
- Трафик по устройствам: экспортёр по `user_id` даёт только сумму по подписке;
  разбивка по HWID технически невозможна без доработки Xray — нужно решение.
- Онлайн-статус пользователя в кабинете: по последнему `last_seen_at` бота или
  по активности в кабинете?
