# Withdrawal check. Build from the repo root:  docker build -f ops/Dockerfile -t doomsday-check .
FROM python:3.12-slim
RUN useradd -m -u 1000 app && mkdir -p /app/data/state && chown -R app /app
WORKDIR /app
COPY ops/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY demo-site ./demo-site
COPY results/processed/e007_ofac_sanctions ./results/processed/e007_ofac_sanctions
USER app
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz')"
CMD ["python", "-m", "src.withdrawal", "--host", "0.0.0.0"]
