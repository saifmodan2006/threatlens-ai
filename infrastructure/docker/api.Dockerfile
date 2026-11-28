FROM python:3.12-slim
WORKDIR /app
COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY apps /app/apps
COPY alembic.ini .
COPY sql /app/sql
ENV PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 threatlens && mkdir /app/artifacts && chown threatlens /app/artifacts
USER threatlens
