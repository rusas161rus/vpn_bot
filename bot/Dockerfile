# Образ бота. Контекст сборки — корень репозитория:
#   docker build -f bot/Dockerfile -t vpn-bot .
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Часовые пояса нужны, чтобы TZ из .env влиял на время в логах.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# Зависимости отдельным слоем: правки кода не пересобирают их заново.
COPY bot/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Только код приложения: тесты, миграции-документация и мусор в образ не нужны.
COPY bot/app ./app

# Непривилегированный пользователь: контейнеру нечего делать от root.
RUN useradd --system --uid 10001 --no-create-home appuser
USER appuser

# Проверка живости: подключение к PostgreSQL (см. compose healthcheck).
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD ["python", "-m", "app.healthcheck"]

CMD ["python", "-m", "app.main"]
