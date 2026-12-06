# Keelson Python SDK

Use `KeelsonClient` to start workflows and query their state through the
Keelson daemon's HTTP API. The SDK does not start the daemon.

From the root of a Keelson checkout, install the SDK with:

```sh
python -m pip install ./sdk/python
```

For a daemon already listening on the default local port:

```python
from keelson import KeelsonClient

client = KeelsonClient("http://127.0.0.1:8080")
print(client.health().status)
```

Use `MockKeelsonClient` in tests that should not call a live daemon:

```python
from keelson import MockKeelsonClient

client = MockKeelsonClient()
run = client.start_workflow("example", {"order_id": 42})
assert client.get_workflow(run.workflow_id).workflow_type == "example"
```

Run the SDK tests from this directory with
`python -m unittest discover tests`.
