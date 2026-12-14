import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import server


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        server.initialize(self.db)
        self.now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)

    def add(self, value, seconds=0, room='room-a'):
        self.db.execute('INSERT INTO readings(room,celsius,recorded_at) VALUES (?,?,?)',
                        (room, value, (self.now + timedelta(seconds=seconds)).isoformat(timespec='microseconds')))

    def test_range_boundaries_order_and_rooms(self):
        self.add(20, -901)
        self.add(22, -1)
        self.add(21, -900)
        self.add(23, 0)
        self.add(24, 1)
        self.add(99, 0, 'room-b')
        result = server.get_history(self.db, 'room-a', 15, now=self.now)
        self.assertEqual([r['celsius'] for r in result['readings']], [21, 22, 23])

    def test_default_limit(self):
        for i in range(65):
            self.add(20, i)
        rows = server.get_history(self.db, 'room-a')['readings']
        self.assertEqual(len(rows), 60)
        self.assertLess(rows[0]['recorded_at'], rows[-1]['recorded_at'])

    def test_alert_activation_recovery_and_equality(self):
        for i in range(2):
            self.add(34, i)
        self.assertFalse(server.get_history(self.db, 'room-a')['alert'])
        self.add(34, 2)
        self.assertTrue(server.get_history(self.db, 'room-a')['alert'])
        self.assertFalse(server.get_history(self.db, 'room-b')['alert'])
        result = server.get_history(self.db, 'room-a', 15, now=self.now + timedelta(days=1))
        self.assertEqual(result['readings'], [])
        self.assertTrue(result['alert'])
        self.add(30, 3)
        self.assertFalse(server.get_history(self.db, 'room-a')['alert'])

    def test_custom_threshold(self):
        for i in range(3):
            self.add(34, i)
        result = server.get_history(self.db, 'room-a', threshold=35)
        self.assertFalse(result['alert'])
        self.assertEqual(result['threshold'], 35)

    def test_configuration(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(server.load_threshold(), 30)
        with patch.dict('os.environ', {'ALERT_THRESHOLD': '32.5'}):
            self.assertEqual(server.load_threshold(), 32.5)
        for value in ('bad', 'nan', 'inf', '101', ''):
            with self.subTest(value=value), patch.dict('os.environ', {'ALERT_THRESHOLD': value}):
                with self.assertRaises(ValueError):
                    server.load_threshold()

    def test_minutes_validation(self):
        self.assertIsNone(server.parse_minutes({}))
        self.assertEqual(server.parse_minutes({'minutes': ['60']}), 60)
        for values in ([''], ['0'], ['-1'], ['1.5'], ['abc'], ['10081'], ['9'*5000], ['15', '60']):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    server.parse_minutes({'minutes': values})

    def test_post_validation_and_persistence(self):
        # Exercise the actual HTTP handler without binding a network socket.
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / 'test.sqlite3'
            with sqlite3.connect(database) as db:
                server.initialize(db)
            invalid = [b'bad', b'\xff', b'{}', b'[]', b'null']
            for value in ('34', True, None, -81, 101, float('nan'), float('inf')):
                invalid.append(json.dumps({'room': 'room-a', 'celsius': value}).encode())
            invalid.append(b'{"room":"missing","celsius":24}')
            with patch.object(server, 'DATABASE', database):
                for body in invalid + [b'{"room":"room-a","celsius":24}']:
                    handler = object.__new__(server.Handler)
                    handler.path = '/readings'
                    handler.headers = {'Content-Length': str(len(body))}
                    handler.rfile = io.BytesIO(body)
                    responses = []
                    handler.respond = lambda code, result: responses.append(code)
                    handler.do_POST()
                    self.assertEqual(responses, [400] if body in invalid else [201])
            with sqlite3.connect(database) as db:
                self.assertEqual(db.execute('SELECT room,celsius FROM readings').fetchall(), [('room-a', 24)])


if __name__ == '__main__':
    unittest.main()
