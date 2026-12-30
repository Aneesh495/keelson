import "../src/wren/core/dag" for Dag
import "../src/wren/core/json" for Json

// Local hypothetical ETL dependency planning. The closures deliberately abort
// if called; a plan evaluates only graph constraints and duration assumptions.
var graph = Dag.new()
for (id in ["extract", "shape", "audit", "publish", "notes"]) {
  graph.addNode(id, Fn.new { |deps| Fiber.abort("A planning example never executes a task") })
}
graph.addDependency("shape", "extract")
graph.addDependency("audit", "extract")
graph.addDependency("publish", "shape")
graph.addDependency("publish", "audit")
var durations = {"extract": 3, "shape": 4, "audit": 2, "publish": 5, "notes": 1}
System.print("DAG_PLAN:" + Json.stringify(graph.plan(durations)))
