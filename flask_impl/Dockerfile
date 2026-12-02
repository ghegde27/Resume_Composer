FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp RESUME_CONTAINER_CHROMIUM=1
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY flask_impl/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY adapters/ ./adapters/
COPY core/ ./core/
COPY domain/ ./domain/
COPY flask_impl/ ./flask_impl/
COPY shared/ ./shared/
COPY templates/ ./templates/

USER 10001:10001
EXPOSE 8001
CMD ["gunicorn", "--bind=0.0.0.0:8001", "--workers=2", "--timeout=60", "flask_impl.api:create_backend()"]
