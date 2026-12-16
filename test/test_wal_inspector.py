"""Verify that JSON mode is pipeable even with an interrupted final append."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib


class InspectorTests(unittest.TestCase):
    def test_json_keeps_valid_prefix_and_reports_truncated_append(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "wal_inspector.py"
        payload = b'{"workflow":"example"}'
        header = struct.pack("<IIQQII", 0x4B45454C, 1, 1, 0, len(payload), zlib.crc32(payload))
        next_header = struct.pack("<IIQQII", 0x4B45454C, 1, 2, 0, len(payload), zlib.crc32(payload))
        with tempfile.TemporaryDirectory() as tmp:
            wal = Path(tmp) / "samples.wal"
            for tail, diagnostic in ((b"", ""), (next_header[:7], "Incomplete trailing header"),
                                     (next_header + payload[:5], "TRUNCATED")):
                with self.subTest(diagnostic=diagnostic):
                    wal.write_bytes(header + payload + tail)
                    result = subprocess.run([sys.executable, str(tool), str(wal), "--json"],
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 1 if diagnostic else 0)
                    self.assertEqual([json.loads(line) for line in result.stdout.splitlines()],
                                     [{"workflow": "example"}])
                    if diagnostic:
                        self.assertIn(diagnostic, result.stderr)
                    else:
                        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
