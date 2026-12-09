FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app.py sensor_store.py mqtt_service.py ./
COPY templates ./templates
ENV MQTT_HOST=192.168.232.253 MQTT_PORT=1883 PORT=5000
EXPOSE 5000
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:5000/health')" || exit 1
# One worker: the MQTT client and in-memory store live inside the process.
CMD ["gunicorn", "--workers", "1", "--threads", "4", "--bind", "0.0.0.0:5000", "app:create_production_app()"]
