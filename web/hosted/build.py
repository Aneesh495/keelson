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
# Capture actual native planning decisions. The independent verifier enumerates
# every path in the five-node fixture instead of using the native topo recurrence.
plan_run = subprocess.run(
    [str(root / "bin/keelson"), "run", "examples/hosted_dag_plan.wren"],
    cwd=root, text=True, capture_output=True, check=True,
)
plan_lines = [x.removeprefix("HOSTED_PLAN:") for x in plan_run.stdout.splitlines()
              if x.startswith("HOSTED_PLAN:")]
assert len(plan_lines) == 1, plan_run.stdout
plans = json.loads(plan_lines[0])
assert [p["id"] for p in plans] == ["balanced", "tied", "audit-heavy", "contention"]
expected_profiles = [
    ({"extract": 3, "shape": 4, "audit": audit, "publish": 5, "notes": 1},
     [("extract", "shape"), ("extract", "audit"), ("shape", "publish"), ("audit", "publish")],
     (total, critical, critical))
    for audit, total, critical in ((2, 15, 12), (4, 17, 12), (8, 21, 16))
]
expected_profiles.append(({"extract":4,"shape":3,"audit":2,"publish":4,"notes":3},
                          [("extract","notes"),("audit","publish")], (16,9,7)))
for scenario, (durations, edges, expected_makespans) in zip(plans, expected_profiles):
    assert scenario["durations"] == durations
    assert [tuple(e) for e in scenario["dependencies"]] == edges
    paths = [(name,) for name in durations]
    for path in paths:
        paths.extend(path + (right,) for left, right in edges if path[-1] == left)
    length = lambda path: sum(durations[name] for name in path)
    makespan = max(map(length, paths))
    expected = {}
    for name, duration in durations.items():
        starts = [p for p in paths if p[0] == name]
        ends = [p for p in paths if p[-1] == name]
        end = max(map(length, ends))
        latest_start = makespan - max(map(length, starts))
        start = end - duration
        expected[name] = {"duration": duration, "earliestStart": start, "earliestFinish": end,
                          "latestStart": latest_start, "latestFinish": latest_start + duration,
                          "slack": latest_start - start, "critical": latest_start == start,
                          "wave": max(len(p) - 1 for p in ends)}
    result = scenario["plan"]
    assert result["makespan"] == makespan and result["tasks"] == expected
    tight = {e for e in edges if expected[e[0]]["critical"] and expected[e[1]]["critical"]
             and expected[e[0]]["earliestFinish"] == expected[e[1]]["earliestStart"]}
    assert len(result["criticalEdges"]) == len(tight)
    assert {tuple(e) for e in result["criticalEdges"]} == tight
    # Independent interval, precedence, and occupancy checks of every
    # bounded native schedule and its native verification receipt.
    assert [item["workers"] for item in scenario["bounded"]] == [1,2,4]
    for capture, expected_finish in zip(scenario["bounded"], expected_makespans):
        workers = capture["workers"]
        bounded = capture["plan"]
        rows = bounded["tasks"]
        assert set(rows) == set(durations)
        assert bounded["makespan"] == expected_finish == max(r["finish"] for r in rows.values())
        for name, row in rows.items():
            assert row["duration"] == durations[name]
            assert isinstance(row["start"], int) and row["start"] >= 0
            assert row["finish"] == row["start"] + row["duration"]
            assert row["worker"] in range(workers)
        assert all(rows[a]["finish"] <= rows[b]["start"] for a,b in edges)
        for worker in range(workers):
            intervals = sorted((r["start"],r["finish"]) for r in rows.values() if r["worker"] == worker)
            assert all(a[1] <= b[0] for a,b in zip(intervals, intervals[1:]))
        peak = max(sum(r["start"] <= t < r["finish"] for r in rows.values())
                   for t in range(expected_finish))
        work_bound = (sum(durations.values()) + workers - 1)//workers
        lower = max(makespan,work_bound)
        assert bounded["lowerBound"] == lower and bounded["gap"] == expected_finish-lower
        assert capture["verification"] == {
            "valid": True, "workers": workers, "makespan": expected_finish,
            "criticalPathBound": makespan, "workBound": work_bound, "lowerBound": lower,
            "gap": expected_finish-lower,"checkedTasks": len(rows),
            "checkedDependencies": len(edges),"peakWorkers": peak,
        }
print("Native Wren DAG plans: 4 unbounded profiles and 12 bounded assignments independently verified.")
source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
payload = json.dumps({"source": source, "runs": runs, "plans": plans}, ensure_ascii=True).replace("<", "\\u003c")
site = here / "site"
site.mkdir(exist_ok=True)
(site / "index.html").write_text((here / "index.html").read_text().replace("__NATIVE_TRACE__", payload))
(site / ".nojekyll").touch()
print("Native Wren success and reverse compensation verified; compiled local trace viewer.")
