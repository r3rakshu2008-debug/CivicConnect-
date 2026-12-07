FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system civicconnect \
    && useradd --system --gid civicconnect --home-dir /app civicconnect \
    && mkdir -p /app/uploads /app/private_uploads \
    && chown -R civicconnect:civicconnect /app

COPY --chown=civicconnect:civicconnect requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=civicconnect:civicconnect backend ./backend
COPY --chown=civicconnect:civicconnect frontend ./frontend
COPY --chown=civicconnect:civicconnect machine_learning ./machine_learning

USER civicconnect
EXPOSE 8080

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 2 --threads 8 --timeout 120 backend.app:app"]
