#!/usr/bin/env python3
"""Issue #22 regressions. Run with TYPEEASY_BIN=/path/to/typeeasy python -m unittest
discover -s tests/regress -p test_issue22_index_assignment.py -v.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('TYPEEASY_BIN', ROOT / 'src' / ('typeeasy.exe' if os.name == 'nt' else 'typeeasy'))).resolve()
FIXTURE = ROOT / 'tests/api/map_assign_empty_list_issue22_api.te'


class IndexAssignmentTests(unittest.TestCase):
    def exercise_workers(self, workers):
        self.assertTrue(BINARY.is_file(), f'Set TYPEEASY_BIN to a compiled engine: {BINARY}')
        # The pool uses port+1 and port+2 for its children. Reserve the whole
        # range while choosing it, so an unrelated listener cannot answer.
        while True:
            sockets = [socket.socket() for _ in range(workers + 1)]
            try:
                sockets[0].bind(('127.0.0.1', 0))
                port = sockets[0].getsockname()[1]
                for offset, sock in enumerate(sockets[1:], 1):
                    sock.bind(('127.0.0.1', port + offset))
                break
            except (OSError, OverflowError):
                continue
            finally:
                for sock in sockets:
                    sock.close()
        base = f'http://127.0.0.1:{port}'
        with tempfile.TemporaryFile(mode='w+b') as log:
            server = subprocess.Popen(
                [str(BINARY), '--api', str(FIXTURE), '--host', '127.0.0.1',
                 '--port', str(port), '--workers', str(workers)],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 30
                while True:
                    try:
                        with urllib.request.urlopen(base + '/health', timeout=1) as response:
                            self.assertEqual(response.status, 200)
                        break
                    except (urllib.error.URLError, OSError):
                        if server.poll() is not None or time.monotonic() >= deadline:
                            self.fail('API did not become ready')
                        time.sleep(0.1)
                expected = {'padron': [], 'indicadores': {'count': 1}}
                routes = {
                    '/api/redacted': expected,
                    '/api/redacted-workaround': expected,
                    '/api/collections': {
                        'replace': [], 'insert': [], 'nested': [{'count': 7}, []],
                        'map': {'count': 7}, 'items': [[], [7], {'count': 7}], 'alias': [7]},
                }
                for route, body in routes.items():
                    for iteration in range(50):
                        context = f'workers={workers} route={route} iteration={iteration + 1}'
                        with urllib.request.urlopen(base + route, timeout=5) as response:
                            self.assertEqual(response.status, 200, context)
                            self.assertEqual(json.load(response), body, context)
                self.assertIsNone(server.poll(), 'API worker pool exited')
            finally:
                if os.name == 'nt':
                    # Killing just the Windows pool parent leaves workers alive.
                    subprocess.run(['taskkill', '/PID', str(server.pid), '/T', '/F'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if server.poll() is None:
                    server.kill()
                server.wait(timeout=10)

    def test_single_worker(self):
        self.exercise_workers(1)

    def test_two_workers(self):
        self.exercise_workers(2)


if __name__ == '__main__':
    unittest.main()
