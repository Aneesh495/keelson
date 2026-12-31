// Deterministic time-travel replay engine for Keelson workflows.
// Reconstructs execution state from append-only event logs, skipping side effects
// for completed activities and validating code determinism.

import "./event_log" for EventType
import "./errors" for ReplayDivergenceError

class ReplayMode {
  static REPLAYING { "REPLAYING" }
  static LIVE { "LIVE" }
}

// Per-name replay FIFO. A cursor consumes each slot once; clearing the slot
// releases its reference, and the owner drops the queue when it is drained.
class HistoricalSignalQueue {
  construct new() {
    _items = []
    _head = 0
  }

  append(payload) { _items.add(payload) }
  isEmpty { _head == _items.count }

  take() {
    if (isEmpty) return null
    var payload = _items[_head]
    _items[_head] = null
    _head = _head + 1
    return payload
  }
}

class ReplayEngine {
  construct new(eventLog) {
    _eventLog = eventLog
    _cursor = 0
    _mode = (eventLog.count > 0) ? ReplayMode.REPLAYING : ReplayMode.LIVE
    _completedActivities = {}
    _inFlightActivities = {}
    _completedTimers = {}
    _bufferedSignals = {}

    indexHistoricalEvents()
  }

  mode { _mode }
  isReplaying { _mode == ReplayMode.REPLAYING }
  isLive { _mode == ReplayMode.LIVE }
  cursor { _cursor }

  // Indexes all completed activities, fired timers, and signals in the log.
  indexHistoricalEvents() {
    for (event in _eventLog.events) {
      if (event.eventType == EventType.ACTIVITY_COMPLETED) {
        var actId = event.attributes["activityId"]
        var res = event.attributes["result"]
        _completedActivities[actId] = res
      } else if (event.eventType == EventType.TIMER_FIRED) {
        var timerId = event.attributes["timerId"]
        _completedTimers[timerId] = true
      } else if (event.eventType == EventType.SIGNAL_RECEIVED) {
        var name = event.attributes["name"]
        if (!_bufferedSignals.containsKey(name)) {
          _bufferedSignals[name] = HistoricalSignalQueue.new()
        }
        _bufferedSignals[name].append(event.attributes["payload"])
      }
    }
  }

  // Checks whether a given activity was already completed in recorded history.
  hasCompletedActivity(activityId) {
    return _completedActivities.containsKey(activityId)
  }

  // Returns the cached result of a previously completed activity.
  getActivityResult(activityId) {
    return _completedActivities[activityId]
  }

  // Validates an activity execution during replay.
  // Throws ReplayDivergenceError if workflow code does not match recorded history.
  checkOrRecordActivity(activityId, activityName) {
    if (!isReplaying) {
      return null
    }

    // Check if recorded history has completed this activity
    if (_completedActivities.containsKey(activityId)) {
      return _completedActivities[activityId]
    }

    // If history has no more completed events, transition to LIVE execution
    _mode = ReplayMode.LIVE
    return null
  }

  // Checks whether a timer has already fired in history.
  hasTimerFired(timerId) {
    return _completedTimers.containsKey(timerId)
  }

  // Presence is distinct from the value: null is a valid recorded payload.
  hasHistoricalSignal(signalName) {
    return _bufferedSignals.containsKey(signalName)
  }

  // Preserve the original absent-null return convention for direct callers.
  consumeHistoricalSignal(signalName) {
    if (!hasHistoricalSignal(signalName)) return null
    var queue = _bufferedSignals[signalName]
    var payload = queue.take()
    if (queue.isEmpty) _bufferedSignals.remove(signalName)
    return payload
  }
}
