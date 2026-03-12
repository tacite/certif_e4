FROM python:3.12-slim
LABEL maintainer="CinéData" description="Ingestion SQL — extraction PostgreSQL source (C10)"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest_sql.py .
CMD ["python", "ingest_sql.py"]
