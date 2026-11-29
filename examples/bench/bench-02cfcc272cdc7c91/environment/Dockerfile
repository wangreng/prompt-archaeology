# Snapshot pinned to 5dd904bfa02da9fbadbff4354765b62c2eb5b8eb
FROM python:3.12.8-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends git tmux asciinema && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==8.3.4
WORKDIR /app
COPY repo/ /app/
