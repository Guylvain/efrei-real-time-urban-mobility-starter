# Image de l'ETL : collecte Dott + Open-Meteo, chargement PostgreSQL et Cassandra.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY starter/ starter/
COPY data_pipeline/ data_pipeline/

RUN useradd --create-home --uid 10001 app
USER app

# Par défaut : une collecte toutes les COLLECT_INTERVAL_SECONDS secondes.
# Dans Kubernetes, le CronJob lance « python -m data_pipeline.run --once ».
CMD ["python", "-m", "data_pipeline.run"]
