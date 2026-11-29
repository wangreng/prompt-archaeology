# Legacy Terminal-Bench build context
FROM python:3.12.8-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git tmux asciinema && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.3.4
WORKDIR /app
COPY environment/repo/ /app/
