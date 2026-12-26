FROM python:3.13-slim
RUN pip install --no-cache-dir aiohttp==3.14.5 && useradd --uid 10001 --no-create-home gate
COPY gate.py /app/gate.py
USER gate
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8091/health', timeout=4)"]
CMD ["python", "/app/gate.py"]
