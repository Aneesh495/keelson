"""Build an explicitly read-only demo from real native Wren output."""
import json
import pathlib
import subprocess

root = pathlib.Path(__file__).resolve().parents[2]
here = pathlib.Path(__file__).resolve().parent
run = subprocess.run(
    [str(root / "bin/keelson"), "run", "examples/hosted_saga_trace.wren"],
    cwd=root, text=True, capture_output=True, check=True,
)
lines = [x.removeprefix("HOSTED_TRACE:") for x in run.stdout.splitlines()
         if x.startswith("HOSTED_TRACE:")]
assert len(lines) == 1, run.stdout
runs = json.loads(lines[0])
ok, fail = runs
assert ok["success"] and ok["status"] == "COMPLETED"
assert [x["step"] for x in ok["events"]] == ["extract", "stage", "validate", "publish"]
assert ok["events"][-1]["result"]["visibleRows"] == 114
assert not fail["success"] and fail["status"] == "COMPENSATED"
assert fail["compensated"] == ["stage", "extract"]
assert not fail["failedCompensations"]
assert [x["event"] for x in fail["events"]] == [
    "completed", "completed", "rejected", "compensating", "compensated",
    "compensating", "compensated",
]
assert [x["step"] for x in fail["events"][-4:]] == ["stage", "stage", "extract", "extract"]
assert [x["result"] for x in fail["events"] if x["event"] == "compensated"] == [
    {"removed": 114}, {"released": 120},
]
source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
payload = json.dumps({"source": source, "runs": runs}, ensure_ascii=True).replace("<", "\\u003c")
site = here / "site"
site.mkdir(exist_ok=True)
(site / "index.html").write_text((here / "index.html").read_text().replace("__NATIVE_TRACE__", payload))
(site / ".nojekyll").touch()
print("Native Wren success and reverse compensation verified; compiled local trace viewer.")
