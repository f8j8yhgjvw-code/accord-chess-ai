FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends stockfish && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN pip install --no-cache-dir flask gunicorn python-chess
COPY app.py /app/
CMD ["sh","-c","gunicorn --workers 2 --timeout 30 --bind 0.0.0.0:${PORT:-8080} app:app"]
