"""MQTT client wrapper: subscribes to sensor topics and feeds a SensorStore."""
import logging

import paho.mqtt.client as mqtt

log = logging.getLogger(__name__)


class MqttService:
    def __init__(self, store, host, port=1883, client_factory=None):
        self.store = store
        self.host = host
        self.port = port
        if client_factory is None:
            def client_factory():
                return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client = client_factory()
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        # Automatic reconnect with exponential back-off (1s .. 30s).
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)

    # paho v2 callback signatures; extra args are tolerated for v1 clients.
    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if hasattr(reason_code, "is_failure"):
            failed = reason_code.is_failure
        else:  # paho v1 style integer return code
            failed = reason_code != 0
        if failed:
            log.warning("MQTT connect failed: %s", reason_code)
            self.store.set_connected(False)
            return
        log.info("MQTT connected to %s:%s", self.host, self.port)
        self.store.set_connected(True)
        # (Re-)subscribe on every connect so subscriptions survive reconnects.
        for topic in self.store.topics:
            client.subscribe(topic)

    def _on_disconnect(self, client, userdata, *args):
        log.warning("MQTT disconnected")
        self.store.set_connected(False)

    def _on_message(self, client, userdata, msg):
        try:
            self.store.update(msg.topic, msg.payload)
        except Exception:  # never let a bad message kill the network thread
            log.exception("error handling message on %s", msg.topic)

    def start(self):
        """Non-blocking: connect_async + background network loop that retries
        forever, so the app starts even when the broker is down."""
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self):
        self.client.loop_stop()
        try:
            self.client.disconnect()
        except Exception:
            pass
