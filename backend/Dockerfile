FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/backend
COPY backend/requirements.txt backend/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock
COPY backend/ ./
COPY sample_data/ /srv/sample_data/
RUN useradd --system app
USER app
EXPOSE 8000
# One process on purpose: workflow threads live inside it. See "Known limitations" in README.md.
CMD ["sh", "-c", "alembic upgrade head && { [ \"$ENVIRONMENT\" = production ] || python -m app.seed; } && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
