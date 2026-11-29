# Legacy Terminal-Bench build context
FROM python:3.12.8-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY environment/repo/ /app/
