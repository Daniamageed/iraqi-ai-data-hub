FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY demo_data/ ./demo_data/
WORKDIR /app/backend
RUN useradd --system hub && mkdir -p /app/storage && chown hub /app/storage
USER hub
ENV PYTHONUTF8=1
# Applies migrations, then serves. PORT is provided by hosts such as Render.
CMD ["sh", "-c", "python -m app.manage migrate && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
