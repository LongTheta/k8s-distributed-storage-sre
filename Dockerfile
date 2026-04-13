FROM python:3.12-slim-bookworm

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY db/init ./db/init

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# Default: API (override CMD for worker)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
