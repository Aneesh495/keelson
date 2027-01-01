import "../src/wren/core/dag" for Dag
import "../src/wren/core/json" for Json

// Synthetic integer-duration dependency graphs only. Every displayed bounded
// assignment is produced and then independently checked by the native core.
class HostedPlans {
  static capture(id, durations, edges) {
    var graph = Dag.new()
    for (name in ["extract", "shape", "audit", "publish", "notes"]) {
      graph.addNode(name, Fn.new { |deps| Fiber.abort("Planning must not execute a task") })
    }
    for (edge in edges) graph.addDependency(edge[1], edge[0])
    var bounded = []
    for (workers in [1, 2, 4]) {
      var plan = graph.schedule(durations, workers)
      bounded.add({"workers": workers, "plan": plan,
                   "verification": graph.verifySchedule(durations, workers, plan["tasks"])})
    }
    return {"id": id, "durations": durations, "dependencies": edges,
            "plan": graph.plan(durations), "bounded": bounded}
  }

  static profile(id, auditDuration) {
    return capture(id, {"extract": 3, "shape": 4, "audit": auditDuration, "publish": 5, "notes": 1},
                   [["extract", "shape"], ["extract", "audit"], ["shape", "publish"], ["audit", "publish"]])
  }
}
System.print("HOSTED_PLAN:" + Json.stringify([
  HostedPlans.profile("balanced", 2),
  HostedPlans.profile("tied", 4),
  HostedPlans.profile("audit-heavy", 8),
  HostedPlans.capture("contention", {"extract": 4, "shape": 3, "audit": 2, "publish": 4, "notes": 3},
                      [["extract", "notes"], ["audit", "publish"]])
]))
