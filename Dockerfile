FROM python:3.14-slim
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt && useradd --create-home --uid 10001 kontur
COPY api api
COPY docs docs
USER kontur
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/healthz')"
CMD ["sh", "-c", "exec python -m uvicorn ${KONTUR_APP:-api.deploy:app} --host 0.0.0.0 --port 8001 --no-access-log"]
