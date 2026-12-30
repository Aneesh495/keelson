"""Independent sparse-plan and narrow detached host acceptance."""
import json
import random
import subprocess
import unittest
from test_dag_plan_cli import BIN, ROOT, invoke


class DetachedDagPlan(unittest.TestCase):
    def test_sparse_native_plan_matches_literal_topological_recurrence(self):
        rng = random.Random(1220)
        ids = [f"n{i:03d}" for i in range(128)]
        durations = {n: rng.randrange(11) for n in ids}
        edges = [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]
                 if rng.randrange(41) == 0]
        incoming = {n: [] for n in ids}
        outgoing = {n: [] for n in ids}
        for a, b in edges:
            incoming[b].append(a)
            outgoing[a].append(b)
        starts, ends, waves = {}, {}, {}
        for n in ids:
            starts[n] = max((ends[p] for p in incoming[n]), default=0)
            ends[n] = starts[n] + durations[n]
            waves[n] = max((waves[p] + 1 for p in incoming[n]), default=0)
        horizon = max(ends.values())
        latest = {}
        for n in reversed(ids):
            latest[n] = min((latest[s] for s in outgoing[n]), default=horizon) - durations[n]
        expected = {n: {
            "duration": durations[n], "earliestStart": starts[n],
            "earliestFinish": ends[n], "latestStart": latest[n],
            "latestFinish": latest[n] + durations[n], "slack": latest[n] - starts[n],
            "critical": latest[n] == starts[n], "wave": waves[n],
        } for n in ids}
        critical = {(a, b) for a, b in edges if
                    expected[a]["critical"] and expected[b]["critical"] and
                    ends[a] == starts[b]}
        tasks = [{"id": n, "duration": durations[n]} for n in ids]
        for _ in range(3):
            rng.shuffle(tasks)
            rng.shuffle(edges)
            run = invoke({"version": 1, "tasks": tasks, "dependencies": edges})
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stderr, "")
            report = json.loads(run.stdout)
            self.assertEqual(report["schema"], "keelson.dag-plan/1")
            plan = report["plan"]
            self.assertEqual(plan["tasks"], expected)
            self.assertEqual(plan["makespan"], horizon)
            self.assertEqual({tuple(e) for e in plan["criticalEdges"]}, critical)
            self.assertEqual(len(plan["criticalEdges"]), len(critical))
        print(f"Detached native DAG: 128 tasks, {len(edges)} edges, three independent orderings")

    def test_capsule_exposes_only_the_plan_command(self):
        for args in ([], ["version"], ["unknown"], ["plan"]):
            result = subprocess.run([str(BIN), *args], cwd=ROOT, text=True,
                                    capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
