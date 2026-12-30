import "../src/wren/core/dag" for Dag
import "../src/wren/core/json" for Json

// All scenarios are hypothetical integer-duration dependency graphs.
class HostedPlans {
  static capture(id, auditDuration) {
    var graph = Dag.new()
    var names = ["extract", "shape", "audit", "publish", "notes"]
    for (name in names) {
      graph.addNode(name, Fn.new { |deps| Fiber.abort("Planning must not execute a task") })
    }
    var edges = [["extract", "shape"], ["extract", "audit"],
                 ["shape", "publish"], ["audit", "publish"]]
    for (edge in edges) graph.addDependency(edge[1], edge[0])
    var durations = {"extract": 3, "shape": 4, "audit": auditDuration, "publish": 5, "notes": 1}
    return {"id": id, "durations": durations, "dependencies": edges, "plan": graph.plan(durations)}
  }
}
System.print("HOSTED_PLAN:" + Json.stringify([
  HostedPlans.capture("balanced", 2),
  HostedPlans.capture("tied", 4),
  HostedPlans.capture("audit-heavy", 8)
]))
