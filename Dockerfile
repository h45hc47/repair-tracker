FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd -m -u 1000 app && mkdir /data && chown app /data
COPY --chown=app alembic.ini .
COPY --chown=app migrations migrations
COPY --chown=app app app
COPY --chown=app scripts/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENV DATABASE_URL=sqlite+aiosqlite:////data/app.db TZ=Europe/Moscow
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
# Один worker: SQLite держит одного писателя
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
