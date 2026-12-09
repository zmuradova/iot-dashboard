"""Thread-safe storage and payload processing for MQTT sensor data."""
import json
import threading
import time

SUPPORTED_TOPICS = (
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
)


class InvalidPayload(ValueError):
    """Raised when an MQTT payload cannot be turned into sensor values."""


def parse_payload(raw):
    """Decode a raw MQTT payload (bytes/str) into a dict of sensor values.

    Accepts a JSON object (kept as is), or a bare JSON scalar/list, which is
    wrapped as {"value": ...}. Anything else raises InvalidPayload.
    """
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidPayload("payload is not valid UTF-8") from exc
    if not isinstance(raw, str) or not raw.strip():
        raise InvalidPayload("empty payload")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InvalidPayload("payload is not valid JSON") from exc
    if data is None:
        raise InvalidPayload("payload is null")
    if isinstance(data, dict):
        if not data:
            raise InvalidPayload("empty JSON object")
        return data
    return {"value": data}


class SensorStore:
    """Holds the latest reading per topic plus the MQTT connection status."""

    def __init__(self, topics=SUPPORTED_TOPICS):
        self._lock = threading.Lock()
        self._topics = tuple(topics)
        self._readings = {}
        self._connected = False
        self._errors = 0
        self._last_error = None

    @property
    def topics(self):
        return self._topics

    def update(self, topic, raw):
        """Process a raw payload for a topic. Returns True if stored.

        Unsupported topics and malformed payloads are counted/ignored and
        never raise.
        """
        if topic not in self._topics:
            self._record_error(f"unsupported topic: {topic}")
            return False
        try:
            values = parse_payload(raw)
        except InvalidPayload as exc:
            self._record_error(f"{topic}: {exc}")
            return False
        with self._lock:
            self._readings[topic] = {"values": values, "timestamp": time.time()}
        return True

    def _record_error(self, message):
        with self._lock:
            self._errors += 1
            self._last_error = message

    def get(self, topic):
        with self._lock:
            item = self._readings.get(topic)
            return dict(item) if item else None

    def set_connected(self, connected):
        with self._lock:
            self._connected = bool(connected)

    def snapshot(self):
        """Return a JSON-serialisable copy of the whole state."""
        with self._lock:
            return {
                "connected": self._connected,
                "errors": self._errors,
                "last_error": self._last_error,
                "server_time": time.time(),
                "sensors": {
                    t: (dict(self._readings[t]) if t in self._readings else None)
                    for t in self._topics
                },
            }
