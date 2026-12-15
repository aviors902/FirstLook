# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    PORT=8000

WORKDIR /app

# Unprivileged user the app runs as (the entrypoint drops to it after fixing volume ownership).
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --no-create-home --shell /usr/sbin/nologin app

# Dependencies first so code changes don't invalidate this layer.
# All packages ship prebuilt wheels, so no compiler is needed.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Collect and compress static files at build time (no secrets needed for this step).
# collectstatic applies FILE_UPLOAD_PERMISSIONS (0640, owned by root), so open them up for the app user.
RUN ALLOW_ROOT=1 DJANGO_SECRET_KEY=build-only DATA_DIR=/tmp/build python manage.py collectstatic --noinput \
    && rm -rf /tmp/build \
    && chmod -R a+rX /app/staticfiles \
    && chmod +x /app/entrypoint.sh \
    && mkdir -p /data && chown app:app /data

VOLUME ["/data"]
# Default port; change it with PORT in .env.
EXPOSE 8000

# Restarts the container after 3 failed checks in a row (see healthcheck.py).
HEALTHCHECK --interval=30s --timeout=8s --start-period=40s --retries=3 \
    CMD ["python", "/app/healthcheck.py"]

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "-c", "/app/gunicorn.conf.py"]
