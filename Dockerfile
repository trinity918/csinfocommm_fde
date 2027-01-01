FROM node:24-alpine AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STORAGE_DIR=/app/storage OMP_THREAD_LIMIT=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 10001 reviewer && mkdir storage && chown reviewer storage
COPY requirements.txt .
RUN pip install --no-cache-dir --no-compile -r requirements.txt
COPY data/generate.py data/
RUN python data/generate.py
COPY policies/ policies/
COPY backend/ backend/
COPY --from=ui /ui/dist frontend/dist
USER reviewer
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import json,os,sys,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/api/health',timeout=3); sys.exit(json.load(r).get('status') != 'ok')"
CMD ["sh","-c","exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --no-server-header"]
