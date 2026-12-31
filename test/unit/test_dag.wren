// Unit tests for Keelson DAG and join barrier patterns.

import "../test_framework" for TestRunner
import "../../src/wren/core/dag" for Dag

TestRunner.describe("DAG Orchestrator and Join Patterns", Fn.new {
  TestRunner.test("topological sort executes in correct dependency order", Fn.new {
    var dag = Dag.new()
    var executionTrace = []

    // Task A has no deps
    dag.addNode("A", Fn.new { |deps|
      executionTrace.add("A")
      return 10
    })

    // Task B depends on A
    dag.addNode("B", Fn.new { |deps|
      executionTrace.add("B")
      return deps["A"] * 2
    })
    dag.addDependency("B", "A")

    // Task C depends on A
    dag.addNode("C", Fn.new { |deps|
      executionTrace.add("C")
      return deps["A"] + 5
    })
    dag.addDependency("C", "A")

    // Task D depends on B and C
    dag.addNode("D", Fn.new { |deps|
      executionTrace.add("D")
      return deps["B"] + deps["C"]
    })
    dag.addDependency("D", "B")
    dag.addDependency("D", "C")

    var results = dag.execute()

    TestRunner.assertEqual(4, executionTrace.count)
    TestRunner.assertEqual("A", executionTrace[0])
    TestRunner.assertTrue((executionTrace[1] == "B" && executionTrace[2] == "C") || (executionTrace[1] == "C" && executionTrace[2] == "B"))
    TestRunner.assertEqual("D", executionTrace[3])

    // Verify values: A=10, B=20, C=15, D=35
    TestRunner.assertEqual(10, results["A"])
    TestRunner.assertEqual(20, results["B"])
    TestRunner.assertEqual(15, results["C"])
    TestRunner.assertEqual(35, results["D"])
  })

  TestRunner.test("circular dependency triggers cycle detection", Fn.new {
    var cyclicDag = Dag.new()
    cyclicDag.addNode("X", Fn.new { |deps| 1 })
    cyclicDag.addNode("Y", Fn.new { |deps| 2 })

    cyclicDag.addDependency("X", "Y")
    cyclicDag.addDependency("Y", "X") // Cycle!

    TestRunner.assertThrows(Fn.new {
      cyclicDag.execute()
    }, "Cyclic graph must abort with cycle error")
  })

  TestRunner.test("duplicate task identifiers fail before damaging graph edges", Fn.new {
    var dag = Dag.new()
    var first = dag.addNode("root", Fn.new { |deps| 2 })
    dag.addNode("child", Fn.new { |deps| deps["root"] + 1 })
    dag.addDependency("child", "root")
    var duplicate = Fiber.new(Fn.new {
      dag.addNode("root", Fn.new { |deps| 99 })
    })
    duplicate.try()
    TestRunner.assertNotNull(duplicate.error)
    TestRunner.assertTrue(dag.nodes["root"] == first)
    TestRunner.assertEqual(2, dag.count)
    TestRunner.assertEqual(3, dag.execute()["child"])
  })

  TestRunner.test("quorum validates bounds before starting a task", Fn.new {
    var invoked = []
    var tasks = [Fn.new {
      invoked.add("called")
      return 7
    }]
    for (bad in [-1, 0.5, 2, "one"]) {
      var attempt = Fiber.new(Fn.new {
        Dag.joinQuorum(tasks, bad)
      })
      attempt.try()
      TestRunner.assertNotNull(attempt.error)
    }
    TestRunner.assertEqual(0, invoked.count)
    TestRunner.assertEqual(0, Dag.joinQuorum(tasks, 0).count)
    TestRunner.assertEqual(0, invoked.count)
    TestRunner.assertEqual(7, Dag.joinQuorum(tasks, 1)[0])
    TestRunner.assertEqual(1, invoked.count)
  })

  TestRunner.test("weighted DAG plan exposes slack and never calls task actions", Fn.new {
    var dag = Dag.new()
    for (id in ["a", "b", "c", "d", "independent"]) {
      dag.addNode(id, Fn.new { |deps| Fiber.abort("Planner executed action") })
    }
    dag.addDependency("b", "a")
    dag.addDependency("c", "a")
    dag.addDependency("d", "b")
    dag.addDependency("d", "c")
    var plan = dag.plan({"a": 3, "b": 4, "c": 2, "d": 5, "independent": 1})
    var rows = plan["tasks"]
    TestRunner.assertEqual(12, plan["makespan"])
    TestRunner.assertEqual(0, rows["a"]["earliestStart"])
    TestRunner.assertEqual(3, rows["c"]["earliestStart"])
    TestRunner.assertEqual(5, rows["c"]["latestStart"])
    TestRunner.assertEqual(2, rows["c"]["slack"])
    TestRunner.assertEqual(7, rows["d"]["earliestStart"])
    TestRunner.assertEqual(2, rows["d"]["wave"])
    TestRunner.assertEqual(11, rows["independent"]["slack"])
    TestRunner.assertTrue(rows["b"]["critical"])
    TestRunner.assertFalse(rows["c"]["critical"])
    TestRunner.assertEqual(2, plan["criticalEdges"].count)
    for (entry in dag.nodes) TestRunner.assertEqual("PENDING", entry.value.status)
  })

  TestRunner.test("every four-node ordered DAG agrees with literal path enumeration", Fn.new {
    var ids = ["a", "b", "c", "d"]
    var weights = [2, 0, 3, 1]
    for (mask in 0...64) {
      var dag = Dag.new()
      var durations = {}
      for (i in 0...4) {
        dag.addNode(ids[i], Fn.new { |deps| Fiber.abort("Unexpected action") })
        durations[ids[i]] = weights[i]
      }
      var matrix = [[], [], [], []]
      var bits = mask
      for (i in 0...4) {
        for (j in 0...4) {
          var edge = false
          if (i < j) {
            edge = bits % 2 == 1
            bits = (bits / 2).floor
            if (edge) dag.addDependency(ids[j], ids[i])
          }
          matrix[i].add(edge)
        }
      }

      // Enumerate every nonempty ordered vertex subset. A subset represents
      // a path exactly when each consecutive pair is an actual edge.
      var longestEnding = [0, 0, 0, 0]
      var longestStarting = [0, 0, 0, 0]
      var longest = 0
      for (subset in 1...16) {
        var path = []
        var value = 0
        var remaining = subset
        for (i in 0...4) {
          if (remaining % 2 == 1) {
            path.add(i)
            value = value + weights[i]
          }
          remaining = (remaining / 2).floor
        }
        var valid = true
        for (i in 1...path.count) {
          if (!matrix[path[i - 1]][path[i]]) valid = false
        }
        if (valid) {
          var first = path[0]
          var last = path[path.count - 1]
          if (value > longestEnding[last]) longestEnding[last] = value
          if (value > longestStarting[first]) longestStarting[first] = value
          if (value > longest) longest = value
        }
      }
      var plan = dag.plan(durations)
      TestRunner.assertEqual(longest, plan["makespan"])
      for (i in 0...4) {
        var row = plan["tasks"][ids[i]]
        TestRunner.assertEqual(longestEnding[i], row["earliestFinish"])
        TestRunner.assertEqual(longestEnding[i] - weights[i], row["earliestStart"])
        TestRunner.assertEqual(longest - longestStarting[i], row["latestStart"])
        TestRunner.assertEqual(row["latestStart"] - row["earliestStart"], row["slack"])
        TestRunner.assertEqual(row["slack"] == 0, row["critical"])
      }
      var expectedEdges = {}
      for (i in 0...4) {
        for (j in 0...4) {
          var before = plan["tasks"][ids[i]]
          var after = plan["tasks"][ids[j]]
          if (matrix[i][j] && before["critical"] && after["critical"] &&
              before["earliestFinish"] == after["earliestStart"]) {
            expectedEdges[ids[i] + ":" + ids[j]] = true
          }
        }
      }
      TestRunner.assertEqual(expectedEdges.count, plan["criticalEdges"].count)
      for (edge in plan["criticalEdges"]) {
        var key = edge[0] + ":" + edge[1]
        TestRunner.assertTrue(expectedEdges.containsKey(key))
        expectedEdges.remove(key)
      }
      TestRunner.assertEqual(0, expectedEdges.count)
    }
  })

  TestRunner.test("planning rejects missing, extra, fractional and cyclic inputs", Fn.new {
    var dag = Dag.new()
    dag.addNode("a", Fn.new { |deps| null })
    dag.addNode("b", Fn.new { |deps| null })
    for (durations in [{"a": 1}, {"a": 1, "other": 2}, {"a": 1, "b": -1},
                       {"a": 1, "b": 0.5}, {"a": 1, "b": "2"}, {"a": 1, "b": 1000001}]) {
      var f = Fiber.new(Fn.new {
        dag.plan(durations)
      })
      f.try()
      TestRunner.assertNotNull(f.error)
    }
    dag.addDependency("b", "a")
    dag.addDependency("a", "b")
    var cycle = Fiber.new(Fn.new {
      dag.plan({"a": 1, "b": 1})
    })
    cycle.try()
    TestRunner.assertNotNull(cycle.error)
    TestRunner.assertEqual(0, Dag.new().plan({})["makespan"])
  })

  TestRunner.test("bounded worker plan is deterministic and action-free", Fn.new {
    var graph = Dag.new()
    for (id in ["d", "c", "b", "a", "gate"]) {
      graph.addNode(id, Fn.new { |deps| Fiber.abort("Unexpected action") })
    }
    graph.addDependency("b", "a")
    graph.addDependency("d", "b")
    graph.addDependency("d", "c")
    graph.addDependency("c", "gate")
    var duration = {"a": 3, "b": 4, "c": 2, "d": 5, "gate": 0}
    var bounded = graph.schedule(duration, 2)
    var rows = bounded["tasks"]
    TestRunner.assertEqual(12, bounded["makespan"])
    TestRunner.assertEqual(12, bounded["lowerBound"])
    TestRunner.assertEqual(0, bounded["gap"])
    TestRunner.assertEqual(0, rows["gate"]["start"])
    TestRunner.assertEqual(null, rows["gate"]["worker"])
    TestRunner.assertEqual(0, rows["a"]["start"])
    TestRunner.assertEqual(0, rows["c"]["start"])
    TestRunner.assertEqual(7, rows["d"]["start"])
    TestRunner.assertEqual(14, graph.schedule(duration, 1)["makespan"])
    for (entry in graph.nodes) TestRunner.assertEqual("PENDING", entry.value.status)
    for (bad in [0, -1, 1.5, 257, "2"]) {
      var failed = Fiber.new(Fn.new { graph.schedule(duration, bad) })
      failed.try()
      TestRunner.assertNotNull(failed.error)
    }
  })

  TestRunner.test("independent verifier accepts external optimum and rejects forged rows", Fn.new {
    var graph = Dag.new()
    for (id in ["a", "b", "zero"]) {
      graph.addNode(id, Fn.new { |deps| Fiber.abort("Unexpected action") })
    }
    graph.addDependency("zero", "a")
    var durations = {"a": 2, "b": 3, "zero": 0}
    var rows = {
      "a": {"duration": 2, "start": 0, "finish": 2, "worker": 0},
      "b": {"duration": 3, "start": 0, "finish": 3, "worker": 1},
      "zero": {"duration": 0, "start": 2, "finish": 2, "worker": null}
    }
    var receipt = graph.verifySchedule(durations, 2, rows)
    TestRunner.assertEqual(3, receipt["makespan"])
    TestRunner.assertEqual(3, receipt["lowerBound"])
    TestRunner.assertEqual(0, receipt["gap"])
    TestRunner.assertEqual(2, receipt["peakWorkers"])
    TestRunner.assertEqual(1, receipt["checkedDependencies"])
    rows["b"]["worker"] = 0
    var overlap = Fiber.new(Fn.new { graph.verifySchedule(durations, 2, rows) })
    overlap.try()
    TestRunner.assertNotNull(overlap.error)
    rows["b"]["worker"] = 1
    rows["zero"]["start"] = 1
    rows["zero"]["finish"] = 1
    var early = Fiber.new(Fn.new { graph.verifySchedule(durations, 2, rows) })
    early.try()
    TestRunner.assertNotNull(early.error)
    for (entry in graph.nodes) TestRunner.assertEqual("PENDING", entry.value.status)
  })

  TestRunner.test("joinAll barrier waits for all branches", Fn.new {
    var tasks = [
      Fn.new { 10 },
      Fn.new { 20 },
      Fn.new { 30 }
    ]

    var results = Dag.joinAll(tasks)
    TestRunner.assertEqual(3, results.count)
    TestRunner.assertEqual(10, results[0])
    TestRunner.assertEqual(20, results[1])
    TestRunner.assertEqual(30, results[2])
  })

  TestRunner.test("joinAny barrier returns first successful result", Fn.new {
    var tasks = [
      Fn.new { Fiber.abort("fast fail") },
      Fn.new { "winner" },
      Fn.new { "backup" }
    ]

    var result = Dag.joinAny(tasks)
    TestRunner.assertEqual("winner", result)
  })

  TestRunner.test("joinQuorum barrier succeeds when quorum threshold met", Fn.new {
    var tasks = [
      Fn.new { "replica-1" },
      Fn.new { Fiber.abort("node down") },
      Fn.new { "replica-3" }
    ]

    var quorum = Dag.joinQuorum(tasks, 2)
    TestRunner.assertEqual(2, quorum.count)
    TestRunner.assertEqual("replica-1", quorum[0])
    TestRunner.assertEqual("replica-3", quorum[1])
  })
})
