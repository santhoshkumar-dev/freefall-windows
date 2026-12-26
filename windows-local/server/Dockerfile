FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir websockets==15.0.1 transcribe-cpp==0.6.0 transcribe-cpp-native==0.6.0 \
 && useradd --uid 10001 --no-create-home ear
COPY ear.py /app/ear.py
USER ear
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8090/health', timeout=4)"]
CMD ["python", "/app/ear.py"]
