import "../src/wren/core/saga" for Saga
import "../src/wren/core/json" for Json

// A synthetic local ETL example. All decisions and event ordering come from the
// original Wren Saga; no filesystem writes, network calls or service credentials.
class HostedTrace {
  static run(fail) {
    var saga = Saga.new(fail ? "rejected-batch" : "accepted-batch")
    var events = []
    saga.onStepComplete(Fn.new { |name, result|
      events.add({"event": "completed", "step": name, "result": result})
    })
    saga.onCompensationStep(Fn.new { |name|
      events.add({"event": "compensating", "step": name})
    })
    saga.addStep("extract", Fn.new { |ctx|
      return {"rows": 120}
    }, Fn.new { |result, ctx|
      events.add({"event": "compensated", "step": "extract", "result": {"released": result["rows"]}})
    })
    saga.addStep("stage", Fn.new { |ctx|
      return {"rows": ctx["extract"]["rows"] - 6}
    }, Fn.new { |result, ctx|
      events.add({"event": "compensated", "step": "stage", "result": {"removed": result["rows"]}})
    })
    saga.addStep("validate", Fn.new { |ctx|
      if (fail) {
        events.add({"event": "rejected", "step": "validate", "result": {"reason": "synthetic schema mismatch"}})
        Fiber.abort("synthetic schema mismatch")
      }
      return {"valid": true}
    }, null)
    saga.addStep("publish", Fn.new { |ctx|
      return {"visibleRows": ctx["stage"]["rows"]}
    }, null)
    var success = saga.execute()
    var steps = []
    for (step in saga.steps) {
      steps.add({"name": step.name, "executed": step.executed, "compensated": step.compensated})
    }
    var report = saga.compensationReport
    return {"id": saga.id, "success": success, "status": saga.status, "events": events, "steps": steps,
      "compensated": report == null ? [] : report.compensatedSteps,
      "failedCompensations": report == null ? [] : report.failedCompensations}
  }
}
System.print("HOSTED_TRACE:" + Json.stringify([HostedTrace.run(false), HostedTrace.run(true)]))
