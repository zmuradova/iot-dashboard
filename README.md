# Arduino IoT Monitoring Dashboard
Flask + MQTT dashboard for Arduino UNO R4 WiFi sensors (`arduino/thermo|distance|knob|movement|buttons`).

- `sensor_store.py` – payload parsing + thread-safe latest-value store
- `mqtt_service.py` – paho client, auto-reconnect, re-subscribe on connect
- `app.py` – Flask app: `/` dashboard (polls `/api/data` every 1 s), `/health`
- `tests/` – pytest, uses fake MQTT client (no broker/Arduino needed)

## Run
    pip install -r requirements-dev.txt
    python -m pytest
    MQTT_HOST=192.168.232.253 python app.py
    # Docker
    docker build -t iot-dashboard . && docker run -p 5000:5000 -e MQTT_HOST=192.168.232.253 iot-dashboard

## Jenkins
Pipeline job -> "Pipeline script from SCM" -> this GitHub repo. The Jenkins agent needs python3, docker and curl.

