"""Exercise HTTP error translation through the public Python SDK."""

from io import BytesIO
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from keelson.client import KeelsonClient
from keelson.exceptions import KeelsonAPIError, KeelsonConnectionError, WorkflowNotFoundError


class TestHttpErrors(unittest.TestCase):
    def test_read_timeout_uses_the_sdk_connection_error(self):
        with patch("urllib.request.urlopen") as open_url:
            response = open_url.return_value.__enter__.return_value
            timeout = TimeoutError("read deadline expired")
            response.read.side_effect = timeout
            for call in (KeelsonClient().health, KeelsonClient().metrics):
                with self.subTest(call=call):
                    with self.assertRaisesRegex(KeelsonConnectionError, "read deadline expired") as caught:
                        call()
                    self.assertIs(caught.exception.__cause__, timeout)

    def test_non_object_json_and_plain_text_keep_status(self):
        for body in (b'["Maintenance"]', b'null', b"maintenance\xff", b""):
            with self.subTest(body=body):
                stream = BytesIO(body)
                error = HTTPError("http://localhost/health", 503, "Unavailable", {}, stream)
                with patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(KeelsonAPIError) as caught:
                        KeelsonClient().health()
                self.assertEqual(caught.exception.status_code, 503)
                self.assertEqual(caught.exception.message, "Unavailable")
                self.assertEqual(caught.exception.payload, {"raw": body.decode(errors="replace")})
                self.assertTrue(stream.closed)

    def test_structured_error_and_workflow_404(self):
        client = KeelsonClient()
        for status in (400, 404):
            with self.subTest(status=status):
                stream = BytesIO(b'{"error":"details","code":"missing"}')
                error = HTTPError("http://localhost/api/v1/workflows/wf42", status, "Error", {}, stream)
                expected = WorkflowNotFoundError if status == 404 else KeelsonAPIError
                with patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(expected) as caught:
                        client.get_workflow("wf42")
                self.assertEqual(caught.exception.status_code, status)
                if status == 404:
                    self.assertEqual(caught.exception.workflow_id, "wf42")
                else:
                    self.assertEqual(caught.exception.message, "details")
                    self.assertEqual(caught.exception.payload["code"], "missing")
                self.assertTrue(stream.closed)

    def test_workflow_subresources_report_the_workflow_id_on_not_found(self):
        client = KeelsonClient()
        calls = (
            lambda: client.get_history("wf42"),
            lambda: client.send_signal("wf42", "ready", {}),
            lambda: client.query("wf42", "step"),
        )
        for call in calls:
            with self.subTest(call=call):
                error = HTTPError("http://localhost/", 404, "Not Found", {}, BytesIO(b"{}"))
                with patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(WorkflowNotFoundError) as caught:
                        call()
                self.assertEqual(caught.exception.workflow_id, "wf42")

    def test_non_workflow_404_remains_an_api_error(self):
        client = KeelsonClient()
        for call in (client.health, client.metrics, lambda: client.start_workflow("example")):
            with self.subTest(call=call):
                error = HTTPError("http://localhost/", 404, "Not Found", {}, BytesIO(b'{"error":"missing route"}'))
                with patch("urllib.request.urlopen", side_effect=error):
                    with self.assertRaises(KeelsonAPIError) as caught:
                        call()
                self.assertNotIsInstance(caught.exception, WorkflowNotFoundError)
                self.assertEqual(caught.exception.status_code, 404)
                self.assertEqual(caught.exception.message, "missing route")
