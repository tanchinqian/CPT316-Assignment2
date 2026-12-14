# CPT316 IoT Energy Usage Monitor

## Official project scope

We selected **Option 1 — Clean energy generation or energy usage monitoring** from the CPT316 Assignment 2 brief for Semester 1 2026/2027. Our project is an **IoT energy usage monitor** for two simulated rooms.

The C++ simulator will publish power readings in watts over MQTT. Node-RED will validate and route the readings in JavaScript. Python will store and analyze them in SQLite. The dashboard will show current power (W), power history, estimated energy usage (kWh) over a selected period, and sustained high usage alerts. Calculate energy from power and elapsed time between timestamped readings.

The current scaffold uses temperature readings. Its MQTT topics, API payloads, alert thresholds, dashboard labels and tests describe that prototype until the energy usage implementation is complete.

The C++ simulator publishes two rooms' temperatures to a local MQTT broker. Node-RED validates the messages in JavaScript and forwards valid readings to Python over HTTP. Python stores the readings in SQLite and evaluates the alert rule. Node-RED serves the dashboard and proxies its history queries to Python.

## Run locally

### One command (macOS/Linux)

With Python 3, Mosquitto (including `mosquitto_pub`), Node-RED and a C++ compiler installed, run:

```bash
python3 run.py
```

The launcher compiles the simulator, starts the broker and backend, waits for the dashboard history API, then starts publishing. Open http://localhost:1880/monitor. Press **Ctrl+C** to stop the services it started. Startup failures also clean up those services. Logs appear in the same terminal.

Stop any previously started project terminals or broker service first: ports 1883, 8000 and 1880 must be free. Existing SQLite readings are preserved. The launcher also searches common Homebrew locations for Mosquitto.

### Separate terminals

The scaffold expects Mosquitto and its `mosquitto_pub` client, Node-RED, Python 3 and a C++ compiler. Start the following in separate terminals from this folder.

1. Start a local MQTT broker listening on port 1883, for example `mosquitto -p 1883`.
2. Run `python backend/server.py`. The Python service creates its SQLite database on first launch.
3. Run `node-red --userDir ./node-red flows.json`. If using an existing editor instead, import `node-red/flows.json` and deploy it.
4. With GCC on Windows, run `g++ -std=c++17 simulator/main.cpp -o simulator/sensor.exe` and then `./simulator/sensor.exe`. On Linux or macOS use `-o simulator/sensor` and run `./simulator/sensor`.
5. Open [the monitor](http://localhost:1880/monitor). Select Room A to see a high temperature alert after three consecutive readings above 30 °C. Room B stays at a normal temperature.

The dashboard polls for recent readings and shows a list. It is served by Node-RED using its built-in HTTP nodes. See [AGENTS.md](AGENTS.md) for the remaining work and ownership.
