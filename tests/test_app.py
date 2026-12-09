"""Unit tests. No Arduino, no MQTT broker, no network required."""
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from mqtt_service import MqttService  # noqa: E402
from sensor_store import SUPPORTED_TOPICS, InvalidPayload, SensorStore, parse_payload  # noqa: E402


class FakeClient:
    """Stands in for paho's Client."""

    def __init__(self):
        self.subscribed = []
        self.started = False

    def reconnect_delay_set(self, **kw):
        pass

    def subscribe(self, topic):
        self.subscribed.append(topic)

    def connect_async(self, *a, **kw):
        pass

    def loop_start(self):
        self.started = True

    def loop_stop(self):
        pass

    def disconnect(self):
        pass


@pytest.fixture
def store():
    return SensorStore()


@pytest.fixture
def client(store):
    app = create_app(store=store, start_mqtt=False)
    return app.test_client()


# --- MQTT payload processing -------------------------------------------------
def test_parse_json_object():
    assert parse_payload(b'{"temperature": 23.5, "unit": "C"}') == {"temperature": 23.5, "unit": "C"}


def test_parse_scalar_is_wrapped():
    assert parse_payload("42") == {"value": 42}
    assert parse_payload(b"true") == {"value": True}


@pytest.mark.parametrize("bad", [b"", b"   ", b"not json", b"\xff\xfe", b"null", b"{}", "{broken"])
def test_parse_invalid_raises(bad):
    with pytest.raises(InvalidPayload):
        parse_payload(bad)


# --- storage and retrieval ---------------------------------------------------
def test_store_and_retrieve(store):
    assert store.update("arduino/thermo", b'{"temperature": 21}') is True
    item = store.get("arduino/thermo")
    assert item["values"] == {"temperature": 21}
    assert item["timestamp"] > 0


def test_latest_value_wins(store):
    store.update("arduino/knob", b"1")
    store.update("arduino/knob", b"2")
    assert store.get("arduino/knob")["values"] == {"value": 2}


def test_get_missing_returns_none(store):
    assert store.get("arduino/distance") is None


def test_snapshot_has_all_topics_even_without_data(store):
    snap = store.snapshot()
    assert set(snap["sensors"]) == set(SUPPORTED_TOPICS)
    assert all(v is None for v in snap["sensors"].values())
    assert snap["connected"] is False


# --- invalid messages / unsupported topics ----------------------------------
def test_invalid_message_is_rejected_and_counted(store):
    assert store.update("arduino/thermo", b"garbage") is False
    snap = store.snapshot()
    assert snap["errors"] == 1
    assert snap["sensors"]["arduino/thermo"] is None


def test_invalid_message_keeps_previous_value(store):
    store.update("arduino/thermo", b"20")
    store.update("arduino/thermo", b"garbage")
    assert store.get("arduino/thermo")["values"] == {"value": 20}


def test_unsupported_topic_ignored(store):
    assert store.update("arduino/other", b"1") is False
    assert store.get("arduino/other") is None
    assert "arduino/other" not in store.snapshot()["sensors"]
    assert store.snapshot()["errors"] == 1


# --- MQTT service (with fake client) ----------------------------------------
def test_service_subscribes_to_all_topics_on_connect(store):
    fake = FakeClient()
    svc = MqttService(store, "broker", 1883, client_factory=lambda: fake)
    svc._on_connect(fake, None, {}, SimpleNamespace(is_failure=False))
    assert sorted(fake.subscribed) == sorted(SUPPORTED_TOPICS)
    assert store.snapshot()["connected"] is True


def test_service_resubscribes_after_reconnect(store):
    fake = FakeClient()
    svc = MqttService(store, "broker", 1883, client_factory=lambda: fake)
    ok = SimpleNamespace(is_failure=False)
    svc._on_connect(fake, None, {}, ok)
    svc._on_disconnect(fake, None, {}, 0)
    assert store.snapshot()["connected"] is False
    svc._on_connect(fake, None, {}, ok)
    assert len(fake.subscribed) == 2 * len(SUPPORTED_TOPICS)
    assert store.snapshot()["connected"] is True


def test_service_failed_connect_marks_disconnected(store):
    fake = FakeClient()
    svc = MqttService(store, "broker", 1883, client_factory=lambda: fake)
    svc._on_connect(fake, None, {}, SimpleNamespace(is_failure=True))
    assert store.snapshot()["connected"] is False
    assert fake.subscribed == []


def test_service_message_handler_never_raises(store):
    fake = FakeClient()
    svc = MqttService(store, "broker", 1883, client_factory=lambda: fake)
    svc._on_message(fake, None, SimpleNamespace(topic="arduino/thermo", payload=b"{bad"))
    svc._on_message(fake, None, SimpleNamespace(topic="arduino/thermo", payload=b'{"t": 1}'))
    assert store.get("arduino/thermo")["values"] == {"t": 1}


def test_service_start_does_not_block_without_broker(store):
    fake = FakeClient()
    svc = MqttService(store, "unreachable", 1883, client_factory=lambda: fake)
    svc.start()
    assert fake.started is True


# --- Flask ------------------------------------------------------------------
def test_app_available(client):
    assert client.get("/").status_code == 200
    r = client.get("/health")
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}


def test_api_empty_state(client):
    r = client.get("/api/data")
    assert r.status_code == 200
    body = r.get_json()
    assert body["connected"] is False
    assert set(body["sensors"]) == set(SUPPORTED_TOPICS)
    assert all(v is None for v in body["sensors"].values())


def test_api_returns_stored_data(store, client):
    store.update("arduino/distance", json.dumps({"cm": 12.5}).encode())
    store.set_connected(True)
    body = client.get("/api/data").get_json()
    assert body["connected"] is True
    assert body["sensors"]["arduino/distance"]["values"] == {"cm": 12.5}


def test_unknown_route_404(client):
    assert client.get("/nope").status_code == 404
