"""Check response media types through public SDK calls."""

from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from keelson.client import KeelsonClient
from keelson.exceptions import KeelsonConnectionError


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

    def test_health_uses_sdk_error_for_a_response_that_is_not_a_json_object(self):
        for media_type, body in (
            ("text/html", b"<h1>Not Keelson</h1>"),
            ("application/json", b"[]"),
            ("application/json", b"{"),
            ("application/json", b"\xff"),
        ):
            with self.subTest(media_type=media_type, body=body):
                with self.response(media_type, body):
                    with self.assertRaisesRegex(KeelsonConnectionError, r"GET /health.*JSON object"):
                        KeelsonClient().health()

    def test_workflow_history_requires_an_array_of_objects(self):
        for body in (b'{}', b'{"events":null}', b'{"events":{}}',
                     b'{"events":"invalid"}', b'{"events":[1]}'):
            with self.subTest(body=body), self.response("application/json", body):
                with self.assertRaisesRegex(KeelsonConnectionError, r"GET .*events.*array"):
                    KeelsonClient().get_history("wf42")

    def test_workflow_history_preserves_event_order_and_empty_arrays(self):
        with self.response("application/json", b'{"events":[]}'):
            self.assertEqual(KeelsonClient().get_history("wf42"), [])
        with self.response("application/json", b'{"events":[{"event_id":9},{"event_id":7}]}'):
            history = KeelsonClient().get_history("wf42")
            self.assertEqual([entry.event_id for entry in history], [9, 7])

    def test_metrics_does_not_treat_a_parameter_as_its_media_type(self):
        with self.response('text/plain; note="application/json"', b"queue_depth 4\n"):
            self.assertEqual(KeelsonClient().metrics(), "queue_depth 4\n")


if __name__ == "__main__":
    unittest.main()
