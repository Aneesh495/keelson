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


    def test_bounded_schedule_against_exhaustive_integer_start_oracle(self):
        names = ("a", "b", "c", "d")
        weights = dict(zip(names, (2, 0, 3, 1)))
        choices = list(itertools.combinations(names, 2))
        horizon = sum(weights.values())

        def feasible(starts, edges, workers):
            if any(starts[b] < starts[a] + weights[a] for a, b in edges):
                return False
            return all(sum(starts[n] <= tick < starts[n] + weights[n] for n in names)
                       <= workers for tick in range(horizon))

        for mask in range(64):
            edges = [edge for i, edge in enumerate(choices) if mask >> i & 1]
            tasks = [{"id": n, "duration": weights[n]} for n in names]
            for workers in (1, 2, 4):
                doc = {"version": 2, "workers": workers, "tasks": tasks, "dependencies": edges}
                result = invoke(doc)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["schema"], "keelson.dag-plan/2")
                plan = report["plan"]
                self.assertEqual(plan["workers"], workers)
                rows = plan["tasks"]
                self.assertEqual(set(rows), set(names))
                starts = {n: rows[n]["start"] for n in names}
                self.assertTrue(feasible(starts, edges, workers))
                for n in names:
                    self.assertEqual(rows[n]["finish"], starts[n]+weights[n])
                    self.assertEqual(rows[n]["duration"], weights[n])
                    if weights[n]:
                        self.assertIn(rows[n]["worker"], range(workers))
                    else:
                        self.assertIsNone(rows[n]["worker"])
                for a,b in itertools.combinations(names, 2):
                    if rows[a]["worker"] is not None and rows[a]["worker"] == rows[b]["worker"]:
                        self.assertTrue(rows[a]["finish"] <= rows[b]["start"] or
                                        rows[b]["finish"] <= rows[a]["start"])
                optimum = min(max(start[n] + weights[n] for n in names)
                              for values in itertools.product(range(horizon+1), repeat=len(names))
                              if feasible((start := dict(zip(names, values))), edges, workers))
                self.assertEqual(plan["makespan"], max(rows[n]["finish"] for n in names))
                self.assertLessEqual(plan["lowerBound"], optimum)
                self.assertLessEqual(optimum, plan["makespan"])
                self.assertEqual(plan["gap"], plan["makespan"] - plan["lowerBound"])
                if workers in (1,4):
                    self.assertEqual(plan["makespan"], optimum)
            reversed_doc = {"version":2,"workers":2,"tasks":list(reversed(tasks)),
                            "dependencies":list(reversed(edges))}
            expected = json.loads(invoke({"version":2,"workers":2,"tasks":tasks,
                                           "dependencies":edges}).stdout)
            self.assertEqual(json.loads(invoke(reversed_doc).stdout), expected)
        print("Bounded native schedule: 192 exhaustive small-instance comparisons and 64 reordered controls")

    def test_bounded_plan_rejects_invalid_worker_caps(self):
        doc = {"version":2,"workers":2,"tasks":[{"id":"a","duration":1}],"dependencies":[]}
        for bad in (0, -1, 1.5, 257, "2", True, None):
            result = invoke({**doc, "workers": bad})
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "")
        result = invoke({"version":2,"workers":1,"tasks":[],"dependencies":[]})
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["plan"]["makespan"],0)


    def test_list_schedule_is_honestly_nonoptimal_on_known_control(self):
        # Two chains a->e and c->d plus independent b. A feasible optimum
        # occupies both workers for eight units, but longest-tail priority
        # gives nine; a claimed exact scheduler would be false.
        weights = dict(zip("abcde",(4,3,2,4,3)))
        doc = {"version":2,"workers":2,"tasks":[{"id":n,"duration":d}
                                                  for n,d in weights.items()],
               "dependencies":[["a","e"],["c","d"]]}
        result = invoke(doc)
        self.assertEqual(result.returncode,0,result.stderr)
        plan = json.loads(result.stdout)["plan"]
        self.assertEqual(plan["lowerBound"],8)
        self.assertEqual(plan["makespan"],9)
        self.assertEqual(plan["gap"],1)
        # Explicit optimal witness: the independent worker timelines
        # are a(0-4), d(4-8) and c(0-2), b(2-5), e(5-8).
        witness = {"a":(0,4,0),"d":(4,8,0),"c":(0,2,1),
                   "b":(2,5,1),"e":(5,8,1)}
        self.assertTrue(all(witness[b][0] >= witness[a][1] for a,b in doc["dependencies"]))
        for worker in (0,1):
            intervals = sorted((a,b) for a,b,w in witness.values() if w==worker)
            self.assertTrue(all(a[1]<=b[0] for a,b in zip(intervals,intervals[1:])))
        self.assertEqual(max(b for a,b,w in witness.values()),plan["lowerBound"])


    def test_verify_external_optimum_and_reject_forged_certificates(self):
        import copy
        weights = dict(zip("abcde", (4,3,2,4,3)))
        witness = {"a":(0,4,0), "d":(4,8,0), "c":(0,2,1),
                   "b":(2,5,1), "e":(5,8,1)}
        rows = {n:{"duration":weights[n], "start":a, "finish":b, "worker":w}
                for n,(a,b,w) in witness.items()}
        doc = {"version":3,"workers":2,"tasks":[{"id":n,"duration":d}
                                                 for n,d in weights.items()],
               "dependencies":[["a","e"],["c","d"]],"schedule":rows}
        result = invoke(doc)
        self.assertEqual(result.returncode,0,result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["schema"],"keelson.dag-plan-verification/1")
        receipt = report["verification"]
        self.assertEqual(receipt, {"valid":True,"workers":2,"makespan":8,
            "lowerBound":8,"criticalPathBound":7,"workBound":8,"gap":0,
            "checkedTasks":5,"checkedDependencies":2,"peakWorkers":2})
        mutations = []
        for key, value in (("start",-1),("finish",3),("worker",2),("duration",5),
                           ("start",0.5),("worker",None),("extra",0),("start",10**10+1)):
            bad = copy.deepcopy(doc)
            bad["schedule"]["a"][key] = value
            mutations.append(bad)
        overlap = copy.deepcopy(doc)
        overlap["schedule"]["b"]["worker"] = 0
        mutations.append(overlap)
        dependency = copy.deepcopy(doc)
        dependency["schedule"]["e"].update(start=1,finish=4,worker=1)
        mutations.append(dependency)
        missing = copy.deepcopy(doc); del missing["schedule"]["e"]
        mutations.append(missing)
        extra = copy.deepcopy(doc); extra["schedule"]["f"] = rows["a"]
        mutations.append(extra)
        for bad in mutations:
            failed = invoke(bad)
            self.assertNotEqual(failed.returncode,0)
            self.assertEqual(failed.stdout.strip(),"")
        zero_doc = {"version":3,"workers":1,"tasks":[{"id":"z","duration":0}],
                    "dependencies":[],"schedule":{"z":{"duration":0,"start":0,"finish":0,"worker":None}}}
        good = invoke(zero_doc)
        self.assertEqual(good.returncode,0,good.stderr)
        self.assertEqual(json.loads(good.stdout)["verification"]["peakWorkers"],0)
        zero_doc["schedule"]["z"]["worker"] = 0
        self.assertNotEqual(invoke(zero_doc).returncode,0)
        print("Independent schedule validator: external optimum, twelve forged row controls and zero events")
