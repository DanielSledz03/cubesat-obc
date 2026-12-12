# Ground station

The Python/FastAPI backend reads the ESP32 gateway’s USB serial JSON Lines, assembles and saves JPEGs, and feeds the browser UI through WebSocket updates. Start it locally with Python 3.10+ and the project requirements:

```sh
cd software/ground-station
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Select the external ESP32 gateway’s port and its matching baud rate. Confirm the STM32 heartbeat and BENCH state before sending commands. Close the serial monitor, recorder or any other process that owns the same port.

Use `python -m pip install -r requirements-dev.txt` and `python -m unittest discover -v` for the software tests. Capture datasets are local runtime output under `data/`. Apply a matching [test variant](../../testing/firmware-variants/README.md) to expose the historical experiment-specific controls.
