FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY crous_bot/ crous_bot/

# Run as an unprivileged user; the state lives in a volume.
RUN useradd --system --uid 10001 bot && mkdir -p /app/data && chown bot /app/data
USER bot
VOLUME ["/app/data"]

ENTRYPOINT ["python", "-m", "crous_bot"]
