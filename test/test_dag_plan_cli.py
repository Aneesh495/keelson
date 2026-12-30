"""Independent offline native CLI acceptance for the weighted DAG planner."""
import itertools
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "keelson"


def invoke(value):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "input.json"
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
        return subprocess.run([str(BIN), "plan", str(path)], cwd=ROOT,
                              text=True, capture_output=True, timeout=15)


class DagPlanCLI(unittest.TestCase):
    def test_every_four_node_ordered_dag_matches_literal_path_oracle(self):
        names = ("a", "b", "c", "d")
        weights = dict(zip(names, (2, 0, 3, 1)))
        choices = list(itertools.combinations(names, 2))
        for mask in range(64):
            edges = [edge for i, edge in enumerate(choices) if mask >> i & 1]
            doc = {"version": 1, "tasks": [{"id": n, "duration": weights[n]} for n in names],
                   "dependencies": edges}
            result = invoke(doc)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            report = json.loads(result.stdout)
            self.assertEqual(report["schema"], "keelson.dag-plan/1")
            paths = [p for width in range(1, 5) for p in itertools.combinations(names, width)
                     if all(edge in edges for edge in zip(p, p[1:]))]
            length = lambda p: sum(weights[n] for n in p)
            makespan = max(map(length, paths))
            expected = {}
            for n in names:
                d = weights[n]
                end = max(length(p) for p in paths if p[-1] == n)
                late = makespan - max(length(p) for p in paths if p[0] == n)
                start = end - d
                expected[n] = {"duration": d, "earliestStart": start, "earliestFinish": end,
                               "latestStart": late, "latestFinish": late + d,
                               "slack": late - start, "critical": late == start,
                               "wave": max(len(p)-1 for p in paths if p[-1] == n)}
            plan = report["plan"]
            self.assertEqual(plan["makespan"], makespan)
            self.assertEqual(plan["tasks"], expected)
            critical = {e for e in edges if expected[e[0]]["critical"] and expected[e[1]]["critical"]
                        and expected[e[0]]["earliestFinish"] == expected[e[1]]["earliestStart"]}
            self.assertEqual({tuple(e) for e in plan["criticalEdges"]}, critical)
            self.assertEqual(len(plan["criticalEdges"]), len(critical))

    def test_invalid_plans_refuse_partial_reports(self):
        task = {"id": "a", "duration": 1}
        b = {"id": "b", "duration": 0}
        good = {"version": 1, "tasks": [task,b], "dependencies": [["a","b"]]}
        cases = [b"", b"not json", b"{} trailing", b"\x00{}", b" " * (1024*1024+1),
                 {**good,"version":2}, {**good,"extra":0}, {**good,"tasks":[task,task]},
                 {**good,"tasks":[{"id":"BAD","duration":1},b]},
                 {**good,"tasks":[{"id":"a","duration":-1},b]},
                 {**good,"tasks":[{"id":"a","duration":0.5},b]},
                 {**good,"tasks":[{"id":"a","duration":1,"unknown":0},b]},
                 {**good,"dependencies":[["a","missing"]]},
                 {**good,"dependencies":[["a","b"],["a","b"]]},
                 {**good,"dependencies":[["a","b"],["b","a"]]}]
        for value in cases:
            with self.subTest(value=repr(value)[:100]):
                result = invoke(value)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), "")
        empty = invoke({"version":1,"tasks":[],"dependencies":[]})
        self.assertEqual(empty.returncode,0,empty.stderr)
        self.assertEqual(json.loads(empty.stdout)["plan"]["makespan"],0)

    def test_duplicate_object_fields_are_not_ambiguous_plan_data(self):
        cases = [
            b'{"version":1,"version":1,"tasks":[],"dependencies":[]}',
            b'{"version":1,"tasks":[{"id":"a","duration":1,"duration":2}],"dependencies":[]}',
            b'{"version":1,"tasks":[{"id":"a","id":"b","duration":1}],"dependencies":[]}',
        ]
        for value in cases:
            with self.subTest(value=value):
                result = invoke(value)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), "")
        good = invoke({"version": 1, "tasks": [{"id": "a", "duration": 2}], "dependencies": []})
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["plan"]["makespan"], 2)
