import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import requests
from bs4 import BeautifulSoup


# Configuration

OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = "nomic-embed-text"
CODING_MODEL = "ollama_chat/qwen2.5-coder:7b"

DATABASE = Path("knowledge.json")
CONTEXT = Path("rag_context.md")

CHUNK_SIZE = 1200
TOP_K = 4
MAX_ATTEMPTS = 3

# Application source files the coding agent may edit
SOURCE_FILES = ["app.py", "sensor_store.py", "mqtt_service.py", "templates/index.html"]
# Tests are read-only for the agent
TEST_FILES = ["tests/test_app.py"]
DEPENDENCIES = "requirements-dev.txt"

# MQTT broker connection parameters (passed to the model as project context)
MQTT_HOST = "192.168.232.253"
MQTT_PORT = 1883
MQTT_TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

# Git publication
GIT_REMOTE = "origin"
GIT_BRANCH = "main"

# Development prompts
PROJECT_PROMPT = f"""Project: Flask real-time dashboard for Arduino UNO R4 WiFi sensor data.
MQTT broker: {MQTT_HOST}:{MQTT_PORT}. Topics: {", ".join(MQTT_TOPICS)}.
Architecture: sensor_store.py (thread-safe store, payload parsing),
mqtt_service.py (paho-mqtt 2.x client, auto-reconnect), app.py (Flask app factory
create_app(store, start_mqtt), routes /, /health, /api/data), templates/index.html
(polls /api/data).
Rules: protect shared data with a lock; never crash on malformed MQTT payloads or
unsupported topics; the app must start and stay up when the broker or sensors are
unavailable; keep tests independent of the broker (use fakes/mocks)."""

TASK_SUFFIX = (
    "\nUse the retrieved documentation as reference."
    "\nPreserve existing functionality."
    "\nDo not modify the existing tests."
)

DOCUMENTATION = [
    # MQTT communication using Python
    "https://eclipse.dev/paho/files/paho.mqtt.python/html/index.html",
    "https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html",
    # Flask web application development
    "https://flask.palletsprojects.com/en/stable/quickstart/",
    "https://flask.palletsprojects.com/en/stable/patterns/javascript/",
    # JSON data processing
    "https://docs.python.org/3.12/library/json.html",
    # Concurrent execution and thread safety
    "https://docs.python.org/3.12/library/threading.html",
    "https://docs.python.org/3.12/library/queue.html",
    # Real-time web-based data visualization
    "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch",
    "https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events",
    # Automated software testing
    "https://flask.palletsprojects.com/en/stable/testing/",
    "https://docs.pytest.org/en/stable/how-to/assert.html",
    "https://docs.pytest.org/en/stable/how-to/fixtures.html",
    "https://docs.pytest.org/en/stable/how-to/monkeypatch.html",
    "https://docs.python.org/3.12/library/unittest.mock.html",
]

os.chdir(Path(__file__).resolve().parent)
os.environ["OLLAMA_API_BASE"] = OLLAMA_URL


# Generate embeddings using Ollama

def embed(texts):
    response = requests.post(
        OLLAMA_URL + "/api/embed",
        json={
            "model": EMBED_MODEL,
            "input": texts
        },
        timeout=300
    )

    response.raise_for_status()

    return response.json()["embeddings"]


# Download and index documentation

def build_knowledge():

    records = []

    for url in DOCUMENTATION:

        print("Downloading:", url)

        try:
            response = requests.get(url, timeout=60)
            response.raise_for_status()
        except requests.RequestException as exc:
            print("  SKIPPED (download failed):", exc)
            continue

        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup.select(
            "script, style, nav, header, footer"
        ):
            tag.decompose()

        main = soup.find("main") or soup.body
        text = main.get_text(" ", strip=True)

        chunks = [
            text[i:i + CHUNK_SIZE]
            for i in range(0, len(text), CHUNK_SIZE - 200)
        ]

        for start in range(0, len(chunks), 16):

            batch = chunks[start:start + 16]

            vectors = embed([
                "search_document: " + chunk
                for chunk in batch
            ])

            for chunk, vector in zip(batch, vectors):

                records.append({
                    "source": url,
                    "text": chunk,
                    "embedding": vector
                })

    DATABASE.write_text(
        json.dumps(records),
        encoding="utf-8"
    )

    print("Indexed chunks:", len(records))


# Retrieve relevant documentation

def retrieve(task):

    records = json.loads(
        DATABASE.read_text(encoding="utf-8")
    )

    query = np.array(
        embed(["search_query: " + task])[0]
    )

    vectors = np.array([
        record["embedding"]
        for record in records
    ])

    scores = (vectors @ query) / (
        np.linalg.norm(vectors, axis=1)
        * np.linalg.norm(query)
        + 1e-12
    )

    indexes = np.argsort(scores)[-TOP_K:][::-1]

    sections = [
        "# Retrieved Technical Documentation"
    ]

    for index in indexes:

        record = records[index]

        print(f"Retrieved: {record['source']}  (score {scores[index]:.3f})")

        sections.append(
            "Source: " + record["source"]
            + "\n\n" + record["text"]
        )

    CONTEXT.write_text(
        "\n\n---\n\n".join(sections),
        encoding="utf-8"
    )


# Execute a shell command

def run(command):

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace"
    )

    output = result.stdout + result.stderr

    print(output)

    return result.returncode, output


# Validate generated code

def test_project():

    code, output = run([
        sys.executable, "-m", "py_compile",
        *[f for f in SOURCE_FILES if f.endswith(".py")],
        *TEST_FILES,
    ])

    if code != 0:
        return code, output

    code, output = run([sys.executable, "-m", "pytest", "-q"])

    if code != 0:
        return code, output

    # Flask availability + JSON API (no MQTT client is started)
    return run([
        sys.executable,
        "-c",
        "from app import create_app; "
        "c = create_app(start_mqtt=False).test_client(); "
        "assert c.get('/').status_code == 200; "
        "assert c.get('/health').status_code == 200; "
        "assert c.get('/api/data').get_json()['sensors'] is not None"
    ])


def install_dependencies():

    code, _ = run([
        sys.executable, "-m", "pip", "install", "-q", "-r", DEPENDENCIES
    ])

    return code == 0


# Invoke Aider

def generate_code(task):

    command = [
        "aider",
        "--model", CODING_MODEL,
        "--edit-format", "whole",
        "--map-tokens", "0",
        "--no-analytics",
        "--no-auto-commits",
        "--no-dirty-commits",
        "--yes-always",
        "--read", str(CONTEXT),
    ]

    for test_file in TEST_FILES:
        command += ["--read", test_file]

    command += ["--message", task]
    command += SOURCE_FILES

    return subprocess.run(command).returncode


# Main agent workflow

def main():

    if "--index" in sys.argv:

        build_knowledge()
        return

    if "--search" in sys.argv:

        # Demonstrate retrieval: python agent.py --search "paho reconnect"
        query = " ".join(sys.argv[sys.argv.index("--search") + 1:])
        retrieve(query)
        print("\nContext written to", CONTEXT)
        return

    code, status = run([
        "git", "status", "--porcelain"
    ])

    if code != 0 or status.strip():

        print("Start with a clean Git working tree.")
        return

    if not DATABASE.exists():

        build_knowledge()

    print("\nInstalling dependencies...")

    if not install_dependencies():

        print("Dependency installation failed.")
        return

    print("\nChecking existing project...")

    code, output = test_project()

    if code != 0:

        print("Fix existing errors before starting.")
        return

    task = input("\nEnter development task: ")

    if not task.strip():
        return

    print("\nRetrieving documentation...")

    retrieve(task)

    prompt = PROJECT_PROMPT + "\n\nTask: " + task + TASK_SUFFIX

    for attempt in range(1, MAX_ATTEMPTS + 1):

        print(f"\nAttempt {attempt}/{MAX_ATTEMPTS}")

        code = generate_code(prompt)

        if code != 0:

            print("Aider execution failed.")
            return

        code, output = test_project()

        if code == 0:

            print("\nAll automated checks passed.")
            break

        prompt = (
            PROJECT_PROMPT
            + "\n\nTask: " + task
            + "\nCorrect the following errors:\n"
            + output[-4000:]
            + "\nDo not modify the existing tests."
        )

    else:

        print("Maximum correction attempts reached.")
        print("Changes were not pushed to GitHub.")
        return

    run(["git", "diff", "--", *SOURCE_FILES])

    code, changes = run([
        "git", "status", "--porcelain"
    ])

    if code != 0 or not changes.strip():

        print("No changes to publish.")
        return

    answer = input(
        "\nCommit and push changes to GitHub? (y/n): "
    )

    if answer.lower() != "y":

        print("Changes remain local.")
        return

    commands = [
        ["git", "add", *SOURCE_FILES],
        ["git", "commit", "-m", "RAG agent: " + task],
        ["git", "push", GIT_REMOTE, GIT_BRANCH]
    ]

    for command in commands:

        code, output = run(command)

        if code != 0:

            print("Git operation failed.")
            return

    print("Code pushed successfully.")
    print("Jenkins will detect the repository update.")


if __name__ == "__main__":

    main()