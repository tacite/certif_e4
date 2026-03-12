FROM python:3.12-slim
LABEL maintainer="CinéData" description="Ingestion Big Data — MovieLens Parquet (C12)"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest_parquet.py .
# Le fichier ratings.parquet est monté via volume dans docker-compose.yml
CMD ["python", "ingest_parquet.py"]
