FROM python:3.12-slim
LABEL maintainer="CinéData" description="Ingestion API REST — TMDb (C8)"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest_tmdb.py .
CMD ["python", "ingest_tmdb.py"]
