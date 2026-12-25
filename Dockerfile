FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml bot.py ./
RUN uv sync --no-dev
RUN useradd --system --uid 10001 bot
USER bot
CMD ["/app/.venv/bin/python", "bot.py"]
