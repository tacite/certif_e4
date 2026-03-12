FROM python:3.12-slim

LABEL maintainer="CinéData — E4 RNCP 37638"
LABEL description="API FastAPI CinéData — exposition DWH multi-sources"

WORKDIR /app

# Dépendances système minimales pour psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

EXPOSE 8000

# Uvicorn avec rechargement automatique en dev
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
