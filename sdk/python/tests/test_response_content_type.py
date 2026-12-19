"""Check response media types through public SDK calls."""

from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from keelson.client import KeelsonClient


class TestResponseContentType(unittest.TestCase):
    def response(self, content_type, body):
        context = MagicMock()
        response = SimpleNamespace(
            headers={"Content-Type": content_type}, read=BytesIO(body).read
        )
        context.__enter__.return_value = response
        return patch("urllib.request.urlopen", return_value=context)

    def test_health_decodes_case_insensitive_json_with_parameters(self):
        with self.response("Application/JSON; charset=UTF-8", b'{"status":"ready"}'):
            self.assertEqual(KeelsonClient().health().status, "ready")

    def test_metrics_does_not_treat_a_parameter_as_its_media_type(self):
        with self.response('text/plain; note="application/json"', b"queue_depth 4\n"):
            self.assertEqual(KeelsonClient().metrics(), "queue_depth 4\n")


if __name__ == "__main__":
    unittest.main()
