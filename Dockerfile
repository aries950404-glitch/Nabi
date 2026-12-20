FROM ghcr.io/astral-sh/uv:0.12.17 AS uv

FROM python:3.9-slim-bookworm AS build

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY manage.py ./
COPY apps/ apps/
COPY config/ config/
COPY templates/ templates/

# Production settings require these variables at import time.
# Static files use local storage, so collection needs only placeholder values.
RUN DJANGO_SETTINGS_MODULE=config.settings.prod \
    DJANGO_SECRET_KEY=collectstatic-placeholder \
    DATABASE_URL=postgresql://placeholder:placeholder@localhost/placeholder \
    R2_ACCOUNT_ID=placeholder \
    R2_BUCKET_NAME=placeholder \
    R2_ACCESS_KEY_ID=placeholder \
    R2_SECRET_ACCESS_KEY=placeholder \
    .venv/bin/python manage.py collectstatic --noinput

FROM python:3.9-slim-bookworm

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.prod \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --system django && useradd --system --gid django django
COPY --from=build /app/ /app/
RUN chown -R django:django /app/staticfiles
USER django

EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "config.wsgi:application"]
