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

    def test_json_outputs_one_line_per_record_without_changing_numeric_spelling(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "wal_inspector.py"
        payloads = [b'{\n  "sample": 1.2300e-5,\r\n  "label": "a\\nb"\n}', b'{"sample": 2}']
        with tempfile.TemporaryDirectory() as tmp:
            wal = Path(tmp) / "records.wal"
            wal.write_bytes(b"".join(
                struct.pack("<IIQQII", 0x4B45454C, 1, lsn, 0, len(payload), zlib.crc32(payload)) + payload
                for lsn, payload in enumerate(payloads, 1)
            ))
            result = subprocess.run([sys.executable, str(tool), str(wal), "--json"],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), 2)
            self.assertIn("1.2300e-5", result.stdout)
            self.assertEqual([json.loads(line) for line in result.stdout.splitlines()],
                             [json.loads(payload) for payload in payloads])

    def test_unknown_header_version_is_not_a_valid_record(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "wal_inspector.py"
        payload = b'{"workflow":"example"}'
        def record(version, lsn):
            return struct.pack("<IIQQII", 0x4B45454C, version, lsn, 0,
                               len(payload), zlib.crc32(payload)) + payload
        with tempfile.TemporaryDirectory() as tmp:
            wal = Path(tmp) / "records.wal"
            for version in (0, 2, 255, 257, 65537):
                wal.write_bytes(record(1, 1) + record(version, 2))
                for options in ([], ["--json"]):
                    with self.subTest(version=version, options=options):
                        result = subprocess.run([sys.executable, str(tool), str(wal), *options],
                                                capture_output=True, text=True, timeout=10)
                        self.assertEqual(result.returncode, 1)
                        self.assertIn("Unsupported WAL version", result.stderr)
                        if options:
                            self.assertEqual(result.stdout.splitlines(), [payload.decode()])
                        else:
                            self.assertIn("1 valid records, 1 corruptions", result.stdout)

    def test_directory_is_a_cli_error_not_a_traceback(self):
        tool = Path(__file__).resolve().parents[1] / "tools" / "wal_inspector.py"
        with tempfile.TemporaryDirectory() as tmp:
            for options in ([], ["--json"]):
                with self.subTest(options=options):
                    result = subprocess.run([sys.executable, str(tool), tmp, *options],
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Unable to read WAL", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
