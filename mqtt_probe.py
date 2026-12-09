"""Task 1: print every message on the Arduino topics so you can document
payload structure, data types and units.  Run: python mqtt_probe.py [seconds]"""
import sys
import time

import paho.mqtt.client as mqtt

HOST, PORT = "192.168.232.253", 1883
TOPICS = ["arduino/thermo", "arduino/distance", "arduino/knob", "arduino/movement", "arduino/buttons"]


def on_connect(c, u, f, rc, p=None):
    print("connected:", rc)
    for t in TOPICS:
        c.subscribe(t)


def on_message(c, u, msg):
    print(f"{time.strftime('%H:%M:%S')} {msg.topic} {msg.payload!r}")


c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
c.on_connect, c.on_message = on_connect, on_message
c.connect(HOST, PORT, 30)
c.loop_start()
time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 30)
c.loop_stop()
