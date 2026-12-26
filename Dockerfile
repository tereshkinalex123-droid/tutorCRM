FROM python:3.14-slim

WORKDIR /tutorcrm

RUN useradd --create-home appuser

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

COPY pyproject.toml uv.lock ./

RUN uv sync --frozen --no-dev

ENV PATH="/tutorcrm/.venv/bin:$PATH"

RUN chown -R appuser:appuser /tutorcrm/.venv

COPY --chown=appuser:appuser . .

USER appuser

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]