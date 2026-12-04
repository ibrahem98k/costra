FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-hosted.txt ./
RUN python -m pip install --no-cache-dir -r requirements-hosted.txt
COPY apps ./apps
COPY config ./config
COPY demo_assets ./demo_assets
COPY scripts ./scripts
COPY static ./static
COPY templates ./templates
COPY manage.py .
EXPOSE 8000
CMD ["python", "-m", "scripts.start_hosted"]
