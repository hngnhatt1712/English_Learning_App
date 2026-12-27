# One image for the API, Alembic migrations and the reminder cron.
# Build (from the repository root):
#   docker build --platform linux/amd64 -t owla-backend backend
# Migrate (never runs on container start; the env file supplies DATABASE_URL and secrets):
#   docker run --rm --env-file <file> owla-backend alembic upgrade head

FROM python:3.14-slim AS build
RUN python -m venv /opt/venv
COPY requirements.txt .
# Every package has a wheel for this platform, so no compiler is needed.
RUN /opt/venv/bin/pip install --no-cache-dir --only-binary=:all: -r requirements.txt

FROM python:3.14-slim
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# Fixed IDs: files mounted at run time, such as the Firebase key, must be readable by UID 10001.
RUN groupadd --gid 10001 owla \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin owla
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
# Copied as root, so the app user can read the code but not change it.
COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
USER 10001:10001
EXPOSE 8000
# Trusting every proxy address is safe only while port 8000 is not reachable from the Internet.
# One worker: the request, database pool and Argon2 limits apply to each process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips=*"]
