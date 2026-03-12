FROM python:3.12-slim
LABEL maintainer="CinéData" description="Ingestion CSV — box-office (C12)"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ingest_csv.py .
COPY data/ ./data/
CMD ["python", "ingest_csv.py"]
