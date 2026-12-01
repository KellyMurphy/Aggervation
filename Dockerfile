# The Aggravation website. Build and run:
#   docker build -t aggravation .
#   docker run -p 8500:8500 -p 127.0.0.1:8501:8501 aggravation
# 8500 is the game; 8501 is the admin portal (keep it private: see README).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

ENV HOST=0.0.0.0 PORT=8500 ADMIN_HOST=0.0.0.0 ADMIN_PORT=8501 AGGRAVATION_REPORTS_DIR=/app/bug_reports \
    AGGRAVATION_GAMES_DIR=/app/games
EXPOSE 8500 8501
CMD ["uv", "run", "--no-sync", "aggervation-web"]
