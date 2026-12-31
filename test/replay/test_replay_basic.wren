// Unit tests for Keelson deterministic workflow replay engine.

import "../test_framework" for TestRunner
import "../../src/wren/core/workflow" for Workflow
import "../../src/wren/core/event_log" for EventLog, EventType
import "../../src/wren/core/replay" for ReplayEngine

class TestOrderWorkflow is Workflow {
  construct new(id) { super(id) }

  execute(input) {
    var inv = executeActivity("reserve_inventory", {"sku": input["sku"]})
    setContext("inventory_res", inv)

    var pay = executeActivity("charge_card", {"amount": input["amount"]})
    setContext("payment_res", pay)

    sleep(100)
    setContext("timer_completed", true)

    return {"status": "SUCCESS", "orderId": input["orderId"]}
  }
}

TestRunner.describe("Deterministic Workflow Replay", Fn.new {
  TestRunner.test("replays completed workflow from event log without calling activities", Fn.new {
    // 1. Synthesize a recorded historical event log from a prior execution
    var history = EventLog.new("order-wf-replay-1")
    history.append(EventType.WORKFLOW_STARTED, 1000, {"orderId": "ORD-123", "amount": 99.95, "sku": "ITEM-X"})
    history.append(EventType.ACTIVITY_SCHEDULED, 1010, {"activityId": "act-1", "name": "reserve_inventory"})
    history.append(EventType.ACTIVITY_COMPLETED, 1020, {"activityId": "act-1", "result": {"reserved": true, "slot": "A1"}})
    history.append(EventType.ACTIVITY_SCHEDULED, 1030, {"activityId": "act-2", "name": "charge_card"})
    history.append(EventType.ACTIVITY_COMPLETED, 1040, {"activityId": "act-2", "result": {"auth": "AUTH-OK", "charged": 99.95}})
    history.append(EventType.TIMER_STARTED, 1050, {"timerId": "timer-1", "durationMs": 100})
    history.append(EventType.TIMER_FIRED, 1150, {"timerId": "timer-1"})

    // 2. Replay workflow against the history log
    var wf = TestOrderWorkflow.new("order-wf-replay-1")
    wf.attachHistory(history)

    var result = wf.execute({"orderId": "ORD-123", "amount": 99.95, "sku": "ITEM-X"})

    // 3. Verify workflow completed instantly from replay cache
    TestRunner.assertEqual("SUCCESS", result["status"])
    TestRunner.assertEqual("ORD-123", result["orderId"])

    // Verify context variables were restored identically
    TestRunner.assertEqual(true, wf.query("inventory_res")["reserved"])
    TestRunner.assertEqual("AUTH-OK", wf.query("payment_res")["auth"])
    TestRunner.assertEqual(true, wf.query("timer_completed"))
  })
})


// Deliberately simple reference: scan and remove the earliest matching
// record from an ordered list. This is independent of the replay index.
class LiteralHistoricalSignals {
  construct new(history) {
    _events = []
    for (event in history.events) {
      if (event.eventType == EventType.SIGNAL_RECEIVED) _events.add(event.attributes)
    }
    _probes = 0
  }
  probes { _probes }
  consumeHistoricalSignal(name) {
    var i = 0
    while (i < _events.count) {
      _probes = _probes + 1
      if (_events[i]["name"] == name) {
        return _events.removeAt(i)["payload"]
      }
      i = i + 1
    }
    return null
  }
}

TestRunner.describe("Historical signal replay", Fn.new {
  TestRunner.test("recorded null is a delivery rather than a live signal wait", Fn.new {
    var history = EventLog.new("signal-replay")
    history.append(EventType.SIGNAL_RECEIVED, 1, {"name": "ready", "payload": null})
    history.append(EventType.SIGNAL_RECEIVED, 2, {"name": "other", "payload": 0})
    history.append(EventType.SIGNAL_RECEIVED, 3, {"name": "ready", "payload": false})
    history.append(EventType.SIGNAL_RECEIVED, 4, {"name": "ready", "payload": ""})
    var wf = Workflow.new("signal-replay")
    wf.attachHistory(history)
    var fiber = Fiber.new(Fn.new {
      return [wf.waitForSignal("ready"), wf.waitForSignal("other"),
              wf.waitForSignal("ready"), wf.waitForSignal("ready")]
    })
    var result = fiber.call()
    TestRunner.assertTrue(result is List, "recorded payload must not yield a live wait")
    TestRunner.assertEqual(4, result.count)
    TestRunner.assertNull(result[0])
    TestRunner.assertEqual(0, result[1])
    TestRunner.assertFalse(result[2])
    TestRunner.assertEqual("", result[3])

    // Once the historical queue is drained, an actual new signal still
    // resumes the normal live mailbox path.
    var pending = Fiber.new(Fn.new { wf.waitForSignal("ready") })
    var wait = pending.call()
    TestRunner.assertEqual("SIGNAL_WAIT", wait["type"])
    wf.receiveSignal("ready", 17)
    TestRunner.assertEqual(17, pending.call())
  })

  TestRunner.test("indexed replay workload agrees with an independent literal FIFO", Fn.new {
    for (shape in [[32, 4], [2048, 64]]) {
      var count = shape[0]
      var names = shape[1]
      var history = EventLog.new("synthetic-signal-workload")
      for (i in 0...count) {
        history.append(EventType.SIGNAL_RECEIVED, i, {
          "name": "s" + (i % names).toString,
          "payload": (i % 11 == 0) ? null : i
        })
      }
      var queries = []
      var k = names - 1
      while (k >= 0) {
        var i = k
        while (i < count) {
          queries.add(["s" + k.toString, (i % 11 == 0) ? null : i])
          i = i + names
        }
        k = k - 1
      }
      var before = []
      var after = []
      var literalProbes = 0
      for (trial in 0...3) {
        var literal = LiteralHistoricalSignals.new(history)
        var replay = ReplayEngine.new(history)
        var modes = (trial % 2 == 0) ? [literal, replay] : [replay, literal]
        for (engine in modes) {
          var start = System.clock
          for (query in queries) {
            TestRunner.assertEqual(query[1], engine.consumeHistoricalSignal(query[0]))
          }
          var elapsed = (System.clock - start) * 1000
          if (engine == literal) {
            before.add(elapsed)
            literalProbes = literal.probes
          } else {
            after.add(elapsed)
          }
          for (i in 0...names) {
            TestRunner.assertNull(engine.consumeHistoricalSignal("s" + i.toString))
          }
          if (engine == replay) {
            for (i in 0...names) TestRunner.assertFalse(replay.hasHistoricalSignal("s" + i.toString))
          }
        }
      }
      var median = Fn.new { |samples|
        var low = samples[0]
        var high = samples[0]
        for (value in samples) {
          if (value < low) low = value
          if (value > high) high = value
        }
        return samples[0] + samples[1] + samples[2] - low - high
      }
      System.print("Historical signal FIFO " + count.toString + " records, " +
        names.toString + " names, literal probes=" + literalProbes.toString +
        ", paired median ms " + median.call(before).toString +
        " -> " + median.call(after).toString)
    }
  })
})
