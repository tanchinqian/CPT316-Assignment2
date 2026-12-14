"""Start the local monitor; press Ctrl+C to stop its services."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def executable(name):
    found = shutil.which(name)
    if not found:
        for directory in ('/opt/homebrew/bin', '/opt/homebrew/sbin',
                          '/opt/homebrew/opt/mosquitto/sbin', '/usr/local/bin',
                          '/usr/local/sbin'):
            candidate = Path(directory) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                found = str(candidate)
                break
    if not found:
        raise RuntimeError(f'Missing {name}. Install Mosquitto, Node-RED and a C++ compiler first.')
    return found


def port_open(port):
    with socket.socket() as connection:
        connection.settimeout(0.2)
        return connection.connect_ex(('127.0.0.1', port)) == 0


def main():
    children = []

    def check_children():
        for name, process in children:
            if process.poll() is not None:
                raise RuntimeError(f'{name} exited with code {process.returncode}; see output above.')

    def start(name, command, env):
        print(f'Starting {name}...', flush=True)
        process = subprocess.Popen(command, cwd=ROOT, env=env, start_new_session=True)
        children.append((name, process))

    def ready(description, check):
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            check_children()
            try:
                if check():
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.25)
        raise RuntimeError(f'Timed out waiting for {description}.')

    def history_ready():
        with urlopen('http://127.0.0.1:1880/api/history?room=room-a', timeout=1) as response:
            return json.load(response).get('room') == 'room-a'

    try:
        broker = executable('mosquitto')
        publisher = executable('mosquitto_pub')
        node_red = executable('node-red')
        compiler = shutil.which('clang++') or executable('g++')
        for port in (1883, 8000, 1880):
            if port_open(port):
                raise RuntimeError(f'Port {port} is already in use. Stop the previous project terminals or service first.')
        env = os.environ.copy()
        env['PATH'] = str(Path(publisher).parent) + os.pathsep + env.get('PATH', '')
        binary = ROOT / 'simulator' / 'sensor'
        print('Compiling simulator...', flush=True)
        subprocess.run([compiler, '-std=c++17', str(ROOT / 'simulator/main.cpp'),
                        '-o', str(binary)], check=True)
        start('MQTT broker', [broker, '-p', '1883'], env)
        ready('MQTT broker', lambda: port_open(1883))
        start('Python backend', [sys.executable, str(ROOT / 'backend/server.py')], env)
        ready('Python backend', lambda: port_open(8000))
        start('Node-RED', [node_red, '--userDir', str(ROOT / 'node-red'), 'flows.json'], env)
        ready('dashboard history API', history_ready)
        start('simulator', [str(binary)], env)
        print('\nDashboard: http://localhost:1880/monitor\nPress Ctrl+C to stop everything.\n', flush=True)
        while True:
            check_children()
            time.sleep(0.5)
    except KeyboardInterrupt:
        print('\nStopping project...', flush=True)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    finally:
        # Each service has its own process group, including publisher subprocesses.
        for _, process in reversed(children):
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 5
        for _, process in reversed(children):
            try:
                process.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
    return 0


if __name__ == '__main__':
    sys.exit(main())
