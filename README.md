# vpn_bot

Новая сборка: Telegram-бот управления VPN-подпиской, личный кабинет и
мониторинг. Подробный план — [docs/PLAN.md](docs/PLAN.md).

## Структура

```
bot/       Telegram-бот (aiogram)
web/       личный кабинет и админка (FastAPI + Jinja2 + HTMX)
shared/    общий код: БД, миграции, клиент Remnawave, безопасность
deploy/    docker-compose для серверов A и B
docs/      план, схема БД, runbook
```

## Быстрый старт бота (локально)

```powershell
cd E:\deepseek\vpn_bot
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r bot\requirements.txt

cd bot
Copy-Item .env.example .env
notepad .env      # вставить TELEGRAM_BOT_TOKEN от @BotFather

E:\deepseek\vpn_bot\.venv\Scripts\python.exe -m app.main
```

В Telegram отправить боту `/start` — должен прийти ответ.

## Статус

Этап 0: каркас и запускаемый бот. Дальше — CI, БД, Remnawave.
