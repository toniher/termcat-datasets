# TERMCAT terminology check API (`termcat serve`).
# Mount a data directory holding out/concepts.parquet (built by `termcat update`) at /data,
# (and dict/, the Catalan dictionary; if missing it is downloaded at start-up),
# or set HF_REPO_ID to download concepts.parquet from the Hugging Face dataset at start-up.
FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 TERMCAT_DATA_DIR=/data
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project
COPY src ./src
RUN uv sync --locked

EXPOSE 8000
CMD ["/app/.venv/bin/termcat", "serve", "--host", "0.0.0.0", "--port", "8000"]
