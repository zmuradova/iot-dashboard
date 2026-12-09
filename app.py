"""Flask dashboard showing real-time Arduino sensor data from MQTT."""
import logging
import os

from flask import Flask, jsonify, render_template

from mqtt_service import MqttService
from sensor_store import SensorStore

MQTT_HOST = os.environ.get("MQTT_HOST", "192.168.232.253")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))


def create_app(store=None, start_mqtt=True):
    app = Flask(__name__)
    app.store = store or SensorStore()
    app.mqtt = None

    if start_mqtt:
        app.mqtt = MqttService(app.store, MQTT_HOST, MQTT_PORT)
        app.mqtt.start()

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/api/data")
    def api_data():
        return jsonify(app.store.snapshot())

    return app


def create_production_app():
    """gunicorn entry point: `gunicorn "app:create_production_app()"`."""
    logging.basicConfig(level=logging.INFO)
    return create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
