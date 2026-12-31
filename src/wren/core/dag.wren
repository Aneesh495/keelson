// Directed Acyclic Graph (DAG) orchestrator and parallel join barriers.
// Provides topological sorting, cycle detection (Kahn's algorithm), and join synchronization:
// joinAll, joinAny, and joinQuorum.

import "./errors" for CircularDependencyError
import "./priority_queue" for PriorityQueue

class DagNode {
  construct new(id, actionFn) {
    _id = id
    _actionFn = actionFn
    _dependencies = []
    _dependents = []
    _status = "PENDING"
    _result = null
    _error = null
  }

  id { _id }
  actionFn { _actionFn }
  dependencies { _dependencies }
  dependents { _dependents }
  status { _status }
  result { _result }
  error { _error }

  isDone { _status == "COMPLETED" || _status == "FAILED" }

  addDependency(node) {
    if (!_dependencies.contains(node)) {
      _dependencies.add(node)
      node.addDependent(this)
    }
  }

  addDependent(node) {
    if (!_dependents.contains(node)) {
      _dependents.add(node)
    }
  }

  markCompleted(res) {
    _status = "COMPLETED"
    _result = res
  }

  markFailed(err) {
    _status = "FAILED"
    _error = err
  }

  toString { "DagNode(" + _id + ", status: " + _status + ", deps: " + _dependencies.count.toString + ")" }
}

class Dag {
  construct new() {
    _nodes = {}
  }

  nodes { _nodes }
  count { _nodes.count }

  // Adds a task node to the DAG with an execution closure.
  addNode(id, actionFn) {
    if (!(id is String) || id.count == 0) Fiber.abort("Task id must be a nonempty string")
    if (_nodes.containsKey(id)) Fiber.abort("Duplicate task node: " + id)
    var node = DagNode.new(id, actionFn)
    _nodes[id] = node
    return node
  }

  // Declares that task 'dependentId' depends on 'dependencyId'.
  addDependency(dependentId, dependencyId) {
    if (!_nodes.containsKey(dependentId)) {
      Fiber.abort("Unknown dependent node: " + dependentId)
    }
    if (!_nodes.containsKey(dependencyId)) {
      Fiber.abort("Unknown dependency node: " + dependencyId)
    }

    _nodes[dependentId].addDependency(_nodes[dependencyId])
  }

  // Performs topological sort using Kahn's algorithm.
  // Throws CircularDependencyError if a cycle is detected.
  topologicalSort() {
    var inDegree = {}
    for (entry in _nodes) {
      inDegree[entry.key] = entry.value.dependencies.count
    }

    var ready = []
    for (entry in inDegree) {
      if (entry.value == 0) {
        ready.add(_nodes[entry.key])
      }
    }

    var sorted = []

    var cursor = 0
    while (cursor < ready.count) {
      var node = ready[cursor]
      cursor = cursor + 1
      sorted.add(node)

      for (dep in node.dependents) {
        inDegree[dep.id] = inDegree[dep.id] - 1
        if (inDegree[dep.id] == 0) {
          ready.add(dep)
        }
      }
    }

    if (sorted.count != _nodes.count) {
      Fiber.abort(CircularDependencyError.new("Cycle detected in DAG").toString)
    }

    return sorted
  }

  // Pure planning pass. Durations are integer abstract time units; this does
  // not invoke task closures, reserve resources, or promise actual runtimes.
  // With unbounded parallelism, the minimum makespan is the longest weighted
  // path. A zero slack task/edge belongs to at least one such critical path.
  plan(durations) {
    if (!(durations is Map) || durations.count != _nodes.count || _nodes.count > 10000) {
      Fiber.abort("DAG plan requires one duration per node, with at most 10000 nodes")
    }
    for (entry in _nodes) {
      if (!durations.containsKey(entry.key)) Fiber.abort("Missing task duration: " + entry.key)
      var duration = durations[entry.key]
      if (!(duration is Num) || duration.floor != duration || duration < 0 || duration > 1000000) {
        Fiber.abort("Task duration must be an integer from 0 to 1000000")
      }
    }

    var order = topologicalSort()
    var earliest = {}
    var finish = {}
    var waves = {}
    var makespan = 0
    for (node in order) {
      var start = 0
      var wave = 0
      for (dep in node.dependencies) {
        if (finish[dep.id] > start) start = finish[dep.id]
        if (waves[dep.id] + 1 > wave) wave = waves[dep.id] + 1
      }
      earliest[node.id] = start
      finish[node.id] = start + durations[node.id]
      waves[node.id] = wave
      if (finish[node.id] > makespan) makespan = finish[node.id]
    }

    var latest = {}
    var rows = {}
    var i = order.count - 1
    while (i >= 0) {
      var node = order[i]
      var end = makespan
      for (dep in node.dependents) {
        if (latest[dep.id] < end) end = latest[dep.id]
      }
      var start = end - durations[node.id]
      latest[node.id] = start
      var slack = start - earliest[node.id]
      rows[node.id] = {
        "duration": durations[node.id],
        "earliestStart": earliest[node.id],
        "earliestFinish": finish[node.id],
        "latestStart": start,
        "latestFinish": end,
        "slack": slack,
        "critical": slack == 0,
        "wave": waves[node.id]
      }
      i = i - 1
    }

    var edges = []
    for (node in order) {
      if (rows[node.id]["critical"]) {
        for (dep in node.dependents) {
          if (rows[dep.id]["critical"] && finish[node.id] == earliest[dep.id]) {
            edges.add([node.id, dep.id])
          }
        }
      }
    }
    return {"makespan": makespan, "tasks": rows, "criticalEdges": edges}
  }

  // Offline nonpreemptive list scheduling on identical workers. This is a
  // feasible heuristic, not an exact optimizer or a worker reservation.
  schedule(durations, workers) {
    if (!(workers is Num) || workers.floor != workers || workers < 1 || workers > 256) {
      Fiber.abort("Worker count must be an integer from 1 to 256")
    }
    var unbounded = plan(durations)
    var horizon = unbounded["makespan"]
    var ids = []
    var work = 0
    for (entry in _nodes) {
      ids.add(entry.key)
      work = work + durations[entry.key]
    }
    // Canonical byte order, independent of map and edge insertion order.
    ids.sort { |a, b|
      var x = a.bytes
      var y = b.bytes
      var i = 0
      while (i < x.count && i < y.count) {
        if (x[i] != y[i]) return x[i] < y[i]
        i = i + 1
      }
      return x.count < y.count
    }
    var remaining = {}
    var priority = {}
    var stride = ids.count + 1
    for (i in 0...ids.count) {
      var id = ids[i]
      remaining[id] = _nodes[id].dependencies.count
      // horizon - latestStart is the longest weighted path starting here.
      // The bounded product is below 2^53, so the packed rank is exact.
      var tail = horizon - unbounded["tasks"][id]["latestStart"]
      priority[id] = -tail * stride + i
    }

    var ready = PriorityQueue.new()
    var instant = PriorityQueue.new()
    var free = PriorityQueue.new()
    var running = PriorityQueue.new()
    for (worker in 0...workers) free.push(worker, worker)
    var enqueue = Fn.new { |id|
      if (durations[id] == 0) {
        instant.push(id, priority[id])
      } else {
        ready.push(id, priority[id])
      }
    }
    var release = Fn.new { |id|
      for (node in _nodes[id].dependents) {
        remaining[node.id] = remaining[node.id] - 1
        if (remaining[node.id] == 0) enqueue.call(node.id)
      }
    }
    for (id in ids) {
      if (remaining[id] == 0) enqueue.call(id)
    }

    var rows = {}
    var clock = 0
    var done = 0
    while (done < ids.count) {
      // Process every completion at this timestamp before selecting tasks.
      while (!running.isEmpty && running.peek()["finish"] == clock) {
        var finished = running.pop()
        free.push(finished["worker"], finished["worker"])
        done = done + 1
        release.call(finished["id"])
      }
      // Instantaneous tasks release successors without consuming a worker.
      while (!instant.isEmpty) {
        var id = instant.pop()
        rows[id] = {"duration": 0, "start": clock, "finish": clock, "worker": null}
        done = done + 1
        release.call(id)
      }
      while (!free.isEmpty && !ready.isEmpty) {
        var id = ready.pop()
        var worker = free.pop()
        var finish = clock + durations[id]
        rows[id] = {"duration": durations[id], "start": clock, "finish": finish, "worker": worker}
        running.push({"id": id, "worker": worker, "finish": finish}, finish * (workers + 1) + worker)
      }
      if (done == ids.count) break
      if (running.isEmpty) Fiber.abort("Bounded schedule made no progress")
      clock = running.peek()["finish"]
    }
    var workBound = (work / workers).ceil
    var lower = horizon
    if (workBound > lower) lower = workBound
    return {"workers": workers, "makespan": clock, "lowerBound": lower,
            "criticalPathBound": horizon, "workBound": workBound,
            "gap": clock - lower, "tasks": rows}
  }

  // Verify a caller-supplied schedule without reproducing the heuristic.
  // Rows may come from any external optimizer, but all checks are pure
  // and limited to the declared hypothetical DAG.
  verifySchedule(durations, workers, rows) {
    if (!(workers is Num) || workers.floor != workers || workers < 1 || workers > 256) {
      Fiber.abort("Worker count must be an integer from 1 to 256")
    }
    var unbounded = plan(durations)
    if (!(rows is Map) || rows.count != _nodes.count) {
      Fiber.abort("Schedule requires exactly one row per task")
    }
    var slots = []
    for (worker in 0...workers) slots.add([])
    var events = []
    var makespan = 0
    var work = 0
    var edgeCount = 0

    for (entry in _nodes) {
      var id = entry.key
      if (!rows.containsKey(id)) Fiber.abort("Missing scheduled task: " + id)
      var row = rows[id]
      if (!(row is Map) || row.count != 4 || !row.containsKey("start") ||
          !row.containsKey("finish") || !row.containsKey("duration") ||
          !row.containsKey("worker")) Fiber.abort("Invalid schedule row: " + id)
      var duration = durations[id]
      var start = row["start"]
      var finish = row["finish"]
      var worker = row["worker"]
      if (!(start is Num) || start.floor != start || start < 0 || start > 10000000000 ||
          !(finish is Num) || finish != start + duration || finish > 10000000000 ||
          row["duration"] != duration) Fiber.abort("Invalid schedule time: " + id)
      if (duration == 0) {
        if (worker != null) Fiber.abort("Zero-duration task must have no worker: " + id)
      } else {
        if (!(worker is Num) || worker.floor != worker || worker < 0 || worker >= workers) {
          Fiber.abort("Invalid worker for task: " + id)
        }
        slots[worker].add([start, finish])
        events.add([start, 1])
        events.add([finish, -1])
      }
      work = work + duration
      if (finish > makespan) makespan = finish
    }

    // Dependency verification is independent of the schedule's dispatch order.
    for (entry in _nodes) {
      for (before in entry.value.dependencies) {
        edgeCount = edgeCount + 1
        if (rows[before.id]["finish"] > rows[entry.key]["start"]) {
          Fiber.abort("Schedule violates dependency: " + before.id + " -> " + entry.key)
        }
      }
    }

    // Verify one worker's assigned intervals, not merely aggregate capacity.
    for (intervals in slots) {
      intervals.sort { |a, b| a[0] < b[0] }
      var end = 0
      for (interval in intervals) {
        if (interval[0] < end) Fiber.abort("Worker intervals overlap")
        end = interval[1]
      }
    }
    events.sort { |a, b| a[0] < b[0] || (a[0] == b[0] && a[1] < b[1]) }
    var active = 0
    var peak = 0
    for (event in events) {
      active = active + event[1]
      if (active < 0 || active > workers) Fiber.abort("Schedule capacity violated")
      if (active > peak) peak = active
    }
    if (active != 0) Fiber.abort("Schedule event accounting is unbalanced")
    var critical = unbounded["makespan"]
    var workBound = (work / workers).ceil
    var lower = critical
    if (workBound > lower) lower = workBound
    if (makespan < lower) Fiber.abort("Schedule violates a certified lower bound")
    return {"valid": true, "workers": workers, "makespan": makespan,
            "criticalPathBound": critical, "workBound": workBound, "lowerBound": lower,
            "gap": makespan - lower, "checkedTasks": _nodes.count,
            "checkedDependencies": edgeCount, "peakWorkers": peak}
  }

  // Executes the DAG nodes in topological order.
  execute() {
    var order = topologicalSort()
    var results = {}

    for (node in order) {
      // Gather dependency results
      var depResults = {}
      for (d in node.dependencies) {
        depResults[d.id] = d.result
      }

      var fiber = Fiber.new(Fn.new {
        return node.actionFn.call(depResults)
      })

      var res = fiber.try()

      if (fiber.error != null) {
        node.markFailed(fiber.error)
        Fiber.abort("DAG execution failed at node " + node.id + ": " + fiber.error.toString)
      } else {
        node.markCompleted(res)
        results[node.id] = res
      }
    }

    return results
  }

  // Barrier joinAll: executes a list of functions, waiting for ALL to complete.
  static joinAll(tasks) {
    var results = []
    for (task in tasks) {
      var fiber = Fiber.new(task)
      var res = fiber.try()
      if (fiber.error != null) {
        Fiber.abort("joinAll task failed: " + fiber.error.toString)
      }
      results.add(res)
    }
    return results
  }

  // Barrier joinAny: returns the result of the FIRST task that succeeds.
  static joinAny(tasks) {
    for (task in tasks) {
      var fiber = Fiber.new(task)
      var res = fiber.try()
      if (fiber.error == null) {
        return res
      }
    }
    Fiber.abort("joinAny: all tasks failed")
  }

  // Barrier joinQuorum: returns results as soon as requiredCount tasks succeed.
  static joinQuorum(tasks, requiredCount) {
    if (!(requiredCount is Num) || requiredCount.floor != requiredCount ||
        requiredCount < 0 || requiredCount > tasks.count) {
      Fiber.abort("joinQuorum: invalid required count")
    }
    if (requiredCount == 0) return []
    var successes = []
    for (task in tasks) {
      var fiber = Fiber.new(task)
      var res = fiber.try()
      if (fiber.error == null) {
        successes.add(res)
        if (successes.count >= requiredCount) {
          return successes
        }
      }
    }
    Fiber.abort("joinQuorum: unable to reach quorum of " + requiredCount.toString + ", only " + successes.count.toString + " succeeded")
  }
}
