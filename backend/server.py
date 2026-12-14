import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATABASE = Path(__file__).with_name("readings.sqlite3")
ROOMS = {"room-a", "room-b"}
MAX_MINUTES = 10080  # Seven days.


def load_threshold():
    try:
        value = float(os.environ.get("ALERT_THRESHOLD", "30"))
        if not math.isfinite(value) or not -80 <= value <= 100:
            raise ValueError
        return value
    except ValueError:
        raise ValueError("ALERT_THRESHOLD must be a finite number from -80 to 100 Celsius") from None


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS readings (
        id INTEGER PRIMARY KEY, room TEXT NOT NULL,
        celsius REAL NOT NULL, recorded_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS readings_room_time ON readings(room, recorded_at)")


def parse_minutes(query):
    values = query.get("minutes")
    if values is None:
        return None
    if len(values) != 1 or not values[0].isascii() or not values[0].isdigit():
        raise ValueError("minutes must be an integer from 1 to 10080")
    # Bound length before conversion, including for excessively large inputs.
    if len(values[0]) > 5 or not 1 <= int(values[0]) <= MAX_MINUTES:
        raise ValueError("minutes must be an integer from 1 to 10080")
    return int(values[0])


def get_history(db, room, minutes=None, threshold=30, now=None):
    if minutes is None:
        rows = db.execute(
            """SELECT celsius, recorded_at FROM readings WHERE room = ?
               ORDER BY recorded_at DESC, id DESC LIMIT 60""", (room,)
        ).fetchall()[::-1]
    else:
        now = now or datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=minutes)
        rows = db.execute(
            """SELECT celsius, recorded_at FROM readings
               WHERE room = ? AND recorded_at >= ? AND recorded_at <= ?
               ORDER BY recorded_at, id""",
            (room, cutoff.isoformat(timespec="microseconds"), now.isoformat(timespec="microseconds")),
        ).fetchall()
    readings = [{"celsius": value, "recorded_at": ts} for value, ts in rows]
    latest = db.execute(
        "SELECT celsius FROM readings WHERE room = ? ORDER BY recorded_at DESC, id DESC LIMIT 3",
        (room,),
    ).fetchall()
    alert = len(latest) == 3 and all(value > threshold for (value,) in latest)
    return {"room": room, "readings": readings, "alert": alert, "threshold": threshold}


class Handler(BaseHTTPRequestHandler):
    def respond(self, code, result):
        body = json.dumps(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/history":
            return self.respond(404, {"error": "Unknown route"})
        query = parse_qs(url.query, keep_blank_values=True)
        room = query.get("room", [""])[0]
        if room not in ROOMS:
            return self.respond(400, {"error": "Unknown room"})
        try:
            minutes = parse_minutes(query)
        except ValueError as error:
            return self.respond(400, {"error": str(error)})
        with closing(sqlite3.connect(DATABASE)) as db:
            return self.respond(200, get_history(db, room, minutes, self.server.alert_threshold))

    def do_POST(self):
        if self.path != "/readings":
            return self.respond(404, {"error": "Unknown route"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError
            reading = json.loads(self.rfile.read(length))
            room = reading["room"]
            value = reading["celsius"]
            if not isinstance(room, str) or room not in ROOMS:
                raise ValueError
            if type(value) not in (int, float) or not -80 <= value <= 100:
                raise ValueError
        except (KeyError, TypeError, ValueError, UnicodeDecodeError):
            return self.respond(400, {"error": "Invalid reading"})
        with closing(sqlite3.connect(DATABASE)) as db, db:
            db.execute(
                "INSERT INTO readings (room, celsius, recorded_at) VALUES (?, ?, ?)",
                (room, value, datetime.now(timezone.utc).isoformat(timespec="microseconds")),
            )
        return self.respond(201, {"saved": True})


if __name__ == "__main__":
    try:
        threshold = load_threshold()
    except ValueError as error:
        raise SystemExit(str(error))
    with closing(sqlite3.connect(DATABASE)) as db, db:
        initialize(db)
    server = HTTPServer(("127.0.0.1", 8000), Handler)
    server.alert_threshold = threshold
    server.serve_forever()
