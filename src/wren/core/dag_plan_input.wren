// Typed offline DAG plan adapter. No task closures or external services are accepted.
import "./dag" for Dag
import "./json" for Json

class DagPlanInput {
  static validId(id) {
    if (!(id is String) || id.count == 0 || id.count > 64) return false
    for (byte in id.bytes) {
      if (!((byte >= 97 && byte <= 122) || (byte >= 48 && byte <= 57) ||
            byte == 45 || byte == 95)) return false
    }
    return true
  }

  static analyze(spec) {
    if (!(spec is Map) || !(spec["tasks"] is List) || !(spec["dependencies"] is List)) {
      Fiber.abort("Plan requires tasks and dependencies")
    }
    var version = spec["version"]
    if (!((version == 1 && spec.count == 3) ||
          (version == 2 && spec.count == 4 && spec.containsKey("workers")) ||
          (version == 3 && spec.count == 5 && spec.containsKey("workers") &&
           spec.containsKey("schedule")))) {
      Fiber.abort("Plan requires version 1, version 2 with workers, or version 3 with schedule")
    }
    var tasks = spec["tasks"]
    var dependencies = spec["dependencies"]
    if (tasks.count > 10000 || dependencies.count > 50000) {
      Fiber.abort("Plan exceeds task or dependency limit")
    }
    var graph = Dag.new()
    var durations = {}
    for (task in tasks) {
      if (!(task is Map) || task.count != 2 || !task.containsKey("duration") ||
          !validId(task["id"])) Fiber.abort("Invalid plan task")
      var id = task["id"]
      graph.addNode(id, Fn.new { |deps| Fiber.abort("Plan must never execute a task") })
      durations[id] = task["duration"]
    }
    var seen = {}
    for (edge in dependencies) {
      if (!(edge is List) || edge.count != 2 || !validId(edge[0]) || !validId(edge[1])) {
        Fiber.abort("Invalid plan dependency")
      }
      var key = edge[0] + ":" + edge[1]
      if (seen.containsKey(key)) Fiber.abort("Duplicate plan dependency")
      seen[key] = true
      graph.addDependency(edge[1], edge[0])
    }
    if (version == 3) {
      return {"schema": "keelson.dag-plan-verification/1",
              "verification": graph.verifySchedule(durations, spec["workers"], spec["schedule"])}
    }
    if (version == 2) {
      return {"schema": "keelson.dag-plan/2", "plan": graph.schedule(durations, spec["workers"])}
    }
    return {"schema": "keelson.dag-plan/1", "plan": graph.plan(durations)}
  }

  static analyzeJson(source) {
    return Json.stringify(analyze(Json.parseUnique(source)))
  }
}
