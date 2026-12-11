import QtQuick
import Quickshell
import Quickshell.Io

Item {
  id: root

  property var settings: ({})
  property bool panelOpen: false

  property bool loaded: false
  property bool configured: true
  property string version: ""
  property var targets: []
  property string busyTargetId: ""
  property string busyAction: ""
  property string statusBanner: ""
  property bool bannerIsError: false

  // Optimistic toggle state per target while start/stop is in flight.
  property var optimisticActive: ({})

  readonly property string pluginDir: Qt.resolvedUrl(".").toString().replace(/^file:\/\//, "")
  readonly property string bridgePath: pluginDir + "dsh_bridge.py"
  readonly property bool busy: actionProcess.running || loginProcess.running
  readonly property bool refreshing: statusProcess.running

  readonly property int refreshIntervalSec: {
    var raw = settings && settings.refreshIntervalSec !== undefined ? Number(settings.refreshIntervalSec) : 10
    if (isNaN(raw)) return 10
    return Math.max(3, Math.min(300, Math.round(raw)))
  }

  readonly property int totalCount: targets.length
  readonly property int activeCount: {
    var count = 0
    for (var i = 0; i < targets.length; i++) {
      if (isTargetActive(targets[i])) count++
    }
    return count
  }

  readonly property string primaryActiveColor: {
    for (var i = 0; i < targets.length; i++) {
      if (isTargetActive(targets[i]) && targets[i].color) return String(targets[i].color)
    }
    return ""
  }

  signal actionCompleted(string targetId, string action, bool ok, string message)

  function isTargetActive(target) {
    if (!target) return false
    var opt = optimisticActive[target.id]
    if (opt !== undefined) return !!opt
    return !!target.active
  }

  function isTargetBusy(targetId) {
    return busy && busyTargetId === targetId
  }

  function clearBanner() {
    statusBanner = ""
    bannerIsError = false
    bannerTimer.stop()
  }

  function showBanner(message, isError) {
    statusBanner = String(message || "")
    bannerIsError = !!isError
    if (statusBanner !== "") bannerTimer.restart()
  }

  function setOptimistic(targetId, value) {
    var next = Object.assign({}, optimisticActive)
    if (value === undefined) delete next[targetId]
    else next[targetId] = !!value
    optimisticActive = next
  }

  function refresh() {
    if (statusProcess.running) return
    _statusStdout = ""
    statusProcess.command = ["python3", bridgePath, "status"]
    statusProcess.running = true
  }

  function runAction(targetId, action, bannerText) {
    if (busy) return
    busyTargetId = targetId
    busyAction = action
    if (action === "start") setOptimistic(targetId, true)
    else if (action === "stop") setOptimistic(targetId, false)
    if (bannerText) showBanner(bannerText, false)
    _actionStdout = ""
    _actionStderr = ""
    actionProcess.command = ["python3", bridgePath, "action", targetId, action]
    actionProcess.running = true
  }

  function submitLogin(targetId, rawToken, bannerText) {
    if (busy) return
    busyTargetId = targetId
    busyAction = "login"
    _pendingToken = String(rawToken || "")
    if (bannerText) showBanner(bannerText, false)
    _loginStdout = ""
    _loginStderr = ""
    loginProcess.command = ["python3", bridgePath, "login", targetId]
    loginProcess.stdinEnabled = true
    loginProcess.running = true
  }

  function targetById(targetId) {
    for (var i = 0; i < targets.length; i++) {
      if (targets[i].id === targetId) return targets[i]
    }
    return null
  }

  function statusSummary() {
    if (!configured) return "unconfigured"
    return activeCount + "/" + totalCount + " running"
  }

  property string _statusStdout: ""
  property string _actionStdout: ""
  property string _actionStderr: ""
  property string _loginStdout: ""
  property string _loginStderr: ""
  property string _pendingToken: ""

  Component.onCompleted: refresh()

  onPanelOpenChanged: {
    if (panelOpen) refresh()
  }

  Timer {
    id: pollTimer
    interval: (root.panelOpen ? Math.min(root.refreshIntervalSec, 5) : root.refreshIntervalSec) * 1000
    running: true
    repeat: true
    onTriggered: root.refresh()
  }

  Timer {
    id: bannerTimer
    interval: root.bannerIsError ? 7000 : 4000
    onTriggered: {
      if (!root.busy) root.clearBanner()
    }
  }

  Process {
    id: statusProcess
    stdout: SplitParser {
      splitMarker: ""
      onRead: function(data) { root._statusStdout += data }
    }
    onExited: function(exitCode) {
      var raw = root._statusStdout.trim()
      if (raw !== "") {
        try {
          var parsed = JSON.parse(raw)
          root.loaded = true
          root.configured = !!parsed.configured
          root.version = String(parsed.version || "")
          if (parsed.targets instanceof Array) {
            root.targets = parsed.targets
          }
          if (!parsed.ok && parsed.error && !root.bannerIsError) {
            root.showBanner(parsed.error, true)
          }
        } catch (e) {
          root.loaded = true
        }
      }
    }
  }

  Process {
    id: actionProcess
    stdout: SplitParser {
      splitMarker: ""
      onRead: function(data) { root._actionStdout += data }
    }
    stderr: SplitParser {
      splitMarker: ""
      onRead: function(data) { root._actionStderr += data }
    }
    onExited: function(exitCode) {
      var tid = root.busyTargetId
      var act = root.busyAction
      var ok = exitCode === 0
      var msg = ""
      var raw = root._actionStdout.trim()
      if (raw !== "") {
        try {
          var parsed = JSON.parse(raw)
          ok = !!parsed.ok
          msg = String(parsed.message || "")
        } catch (e) {}
      }
      if (!ok && msg === "") msg = root._actionStderr.trim() || "Command failed."
      root.setOptimistic(tid, undefined)
      root.busyTargetId = ""
      root.busyAction = ""
      if (!ok) {
        root.showBanner(msg, true)
      } else if (msg !== "") {
        root.showBanner(msg, false)
      } else {
        root.clearBanner()
      }
      root.refresh()
      root.actionCompleted(tid, act, ok, msg)
    }
  }

  Process {
    id: loginProcess
    stdout: SplitParser {
      splitMarker: ""
      onRead: function(data) { root._loginStdout += data }
    }
    stderr: SplitParser {
      splitMarker: ""
      onRead: function(data) { root._loginStderr += data }
    }
    onStarted: {
      if (root._pendingToken !== "") {
        loginProcess.write(root._pendingToken + "\n")
        root._pendingToken = ""
      }
      loginProcess.stdinEnabled = false
    }
    onExited: function(exitCode) {
      root._pendingToken = ""
      var tid = root.busyTargetId
      var ok = exitCode === 0
      var msg = ""
      var raw = root._loginStdout.trim()
      if (raw !== "") {
        try {
          var parsed = JSON.parse(raw)
          ok = !!parsed.ok
          msg = String(parsed.message || "")
        } catch (e) {}
      }
      if (!ok && msg === "") msg = root._loginStderr.trim() || "Sign-in failed."
      root.busyTargetId = ""
      root.busyAction = ""
      root.showBanner(msg, !ok)
      root.refresh()
      root.actionCompleted(tid, "login", ok, msg)
    }
  }
}
