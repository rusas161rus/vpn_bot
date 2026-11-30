# Развёртывание бота

Серверу нужны только Docker с плагином Compose, два файла и доступ к GHCR.
Код бота живёт в образе, на сервере его нет.

Готовые примеры обоих файлов с заполненными значениями — в корневом
[README.md](../README.md), раздел «Развёртывание».

## 1. Что положить на сервер

```
/opt/vpn-bot/
├─ docker-compose.yml   # из репозитория, deploy/docker-compose.yml
└─ .env                 # из deploy/.env.example, заполненный
```

Каталог может быть любым: имя проекта зафиксировано в compose
(`name: vpn-bot`), поэтому контейнеры и том создаются с одинаковыми именами.

## 2. Доступ к образу

Пакет в GHCR по умолчанию приватный. На сервере один раз:

```bash
# токен GitHub с правом read:packages
echo "<TOKEN>" | docker login ghcr.io -u <github-username> --password-stdin
```

Если пакет сделан публичным (GitHub → Packages → vpn-bot → Change visibility),
логин не нужен.

## 3. Запуск

```bash
cd /opt/vpn-bot
docker compose up -d
docker compose ps
docker compose logs -f bot
```

Ожидаемые строки в логах:

```
INFO Применена миграция 0001_core.sql
...
INFO PostgreSQL подключён: postgres:5432/vpn_bot
INFO Бот запущен, получаю обновления
```

Таблицы создаются сами при первом старте — отдельного шага «выполнить SQL» нет.

## 4. Обновление

```bash
cd /opt/vpn-bot
docker compose pull
docker compose up -d
```

Compose пересоздаст только контейнер бота, база и её том останутся на месте.

Откат на предыдущую версию: в `.env` поменять `BOT_IMAGE` на конкретный тег
(`...:sha-abc1234`) и снова `docker compose up -d`.

## 5. Где данные

| Что | Где |
|---|---|
| База | именованный том `vpn-bot-pgdata` (управляет Docker) |
| Настройки | `.env` рядом с compose (монтируется в контейнер как `/app/.env`) |
| Логи | stdout, ограничены 10 МБ × 3 файла |

Физический путь тома: `docker volume inspect vpn-bot-pgdata --format '{{ .Mountpoint }}'`.

Если данные нужны в явном каталоге (например, на отдельном диске), в compose
добавьте:

```yaml
volumes:
  pgdata:
    name: vpn-bot-pgdata
    driver_opts:
      type: none
      o: bind
      device: /srv/vpn-bot/pgdata
```

Это делается только **до** первого запуска: у существующего тома настройка не
применится.

## 6. Резервная копия

```bash
# дамп
docker compose exec -T postgres pg_dump -U vpn_bot vpn_bot | gzip > vpn_bot-$(date +%F).sql.gz

# восстановление
gunzip -c vpn_bot-2026-12-01.sql.gz | docker compose exec -T postgres psql -U vpn_bot -d vpn_bot
```

## 7. Если compose лежит в другом каталоге

```bash
docker compose \
  --project-directory /opt/vpn-bot \
  -f /opt/vpn-bot/docker-compose.yml \
  --env-file /opt/vpn-bot/.env \
  up -d
```

Или разово указать путь к `.env` через `ENV_FILE=/opt/vpn-bot/.env`.

## 8. Смена пароля базы

`POSTGRES_PASSWORD` действует только при создании тома. Для существующей базы:

```bash
docker compose exec postgres psql -U vpn_bot -d vpn_bot \
  -c "ALTER USER vpn_bot WITH PASSWORD 'новый-пароль';"
```

И только потом менять `DB_PASSWORD` в `.env`.

## 9. Частые ошибки

| Симптом | Причина |
|---|---|
| `Заполните DB_PASSWORD` | пустой `DB_PASSWORD` в `.env` |
| `401 Unauthorized` при pull | не выполнен `docker login ghcr.io` или у токена нет `read:packages` |
| `connection refused` к базе | контейнер postgres не healthy: `docker compose logs postgres` |
| Бот в `restarting` | ошибка конфигурации: `docker compose logs --tail=50 bot` |
| `REMNAWAVE_NODE_MAP: некорректный JSON` | сломаны кавычки в `.env` |
