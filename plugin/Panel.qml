import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Panel {
  id: root
  moduleName: "dsh-menu.panel"
  ipcTarget: "dsh-menu.panel"
  manageIpc: false

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property int cursorIndex: 0
  property bool cursorActive: false
  property string expandedTargetId: ""
  property string loginTargetId: ""
  property string loginDraft: ""
  property bool loginRevealed: false

  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color urgent: bar ? bar.urgent : Commons.Color.urgent
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property color fainter: Qt.darker(foreground, 1.95)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property color barAccent: service.primaryActiveColor !== "" ? service.primaryActiveColor : Commons.Color.accent

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  Service {
    id: service
    settings: root.settings
    panelOpen: root.opened

    onActionCompleted: function(targetId, action, ok, message) {
      if (ok && (action === "open" || action === "login" || action === "logs" || action === "service-logs")) {
        if (action === "login") {
          root.loginTargetId = ""
          root.loginDraft = ""
          root.loginRevealed = false
        }
        root.close()
      }
    }
  }

  onOpenedChanged: {
    if (opened) {
      cursorActive = false
      clampCursor()
    } else {
      loginTargetId = ""
      loginDraft = ""
      loginRevealed = false
    }
  }

  function clampCursor() {
    if (service.targets.length === 0) {
      cursorIndex = 0
      return
    }
    cursorIndex = Math.max(0, Math.min(cursorIndex, service.targets.length - 1))
  }

  function selectedTarget() {
    if (service.targets.length === 0) return null
    clampCursor()
    return service.targets[cursorIndex]
  }

  function moveCursor(dy) {
    if (service.targets.length === 0) return
    cursorActive = true
    cursorIndex = Math.max(0, Math.min(service.targets.length - 1, cursorIndex + dy))
  }

  function toggleExpand(targetId) {
    if (expandedTargetId === targetId) {
      expandedTargetId = ""
      if (loginTargetId === targetId) {
        loginTargetId = ""
        loginDraft = ""
        loginRevealed = false
      }
    } else {
      expandedTargetId = targetId
    }
  }

  function beginLogin(target) {
    if (!target || target.kind === "local") return
    expandedTargetId = target.id
    loginTargetId = target.id
    loginDraft = ""
    loginRevealed = false
  }

  function cancelLogin() {
    loginTargetId = ""
    loginDraft = ""
    loginRevealed = false
    if (panel.loadedContent) panel.loadedContent.forceActiveFocus()
  }

  function submitLogin(target) {
    if (!target) return
    var token = loginDraft.trim()
    if (token === "") return
    loginDraft = ""
    loginRevealed = false
    service.submitLogin(target.id, token, strings.t("status.authenticating").arg(target.label))
  }

  function openTarget(target) {
    if (!target || service.busy) return
    service.runAction(target.id, "open", strings.t("status.opening").arg(target.label))
  }

  function toggleTarget(target) {
    if (!target || service.busy) return
    if (service.isTargetActive(target)) {
      service.runAction(target.id, "stop", strings.t("status.stopping").arg(target.label))
    } else {
      service.runAction(target.id, "start", strings.t("status.starting").arg(target.label))
    }
  }

  function toggleAutostart(target) {
    if (!target || service.busy) return
    var action = target.enabled ? "disable" : "enable"
    service.runAction(target.id, action, "")
  }

  function openLogs(target) {
    if (!target || service.busy) return
    service.runAction(target.id, "logs", "")
  }

  function openServiceLogs(target) {
    if (!target || !target.managedService || service.busy) return
    service.runAction(target.id, "service-logs", "")
  }

  function stopRemoteService(target) {
    if (!target || !target.managedService || service.busy) return
    service.runAction(target.id, "stop-service", strings.t("status.stoppingService").arg(target.label))
  }

  function updateLocal() {
    if (service.busy) return
    service.runAction("local", "update", strings.t("status.updating"))
  }

  function quickOpenDefault() {
    if (service.targets.length === 0) return
    for (var i = 0; i < service.targets.length; i++) {
      if (service.isTargetActive(service.targets[i])) {
        openTarget(service.targets[i])
        return
      }
    }
    openTarget(service.targets[0])
  }

  function badgeTextFor(target) {
    if (!target) return ""
    if (service.isTargetBusy(target.id)) return strings.t("badge.busy")
    if (target.state === "ready") return strings.t("badge.ready")
    if (target.state === "starting") return strings.t("badge.starting")
    if (target.state === "failed") return strings.t("badge.failed")
    return strings.t("badge.stopped")
  }

  function badgeColorFor(target) {
    if (!target) return dim
    if (service.isTargetBusy(target.id) || target.state === "starting") return Commons.Color.accent
    if (target.state === "ready") return target.color || Commons.Color.accent
    if (target.state === "failed") return urgent
    return dim
  }

  function tooltipSummary() {
    if (!service.configured) return strings.t("tooltip.unconfigured")
    if (service.activeCount === 0) return strings.t("tooltip.none")
    return strings.tn("tooltip.active", service.activeCount)
      .arg(Commons.I18n.formatNumber(service.activeCount))
      .arg(Commons.I18n.formatNumber(service.totalCount))
  }

  ShellIpc {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function show(): void { root.open() }
    function hide(): void { root.close() }
    function toggle(): void { root.toggle() }
    function refresh(): string { service.refresh(); return "ok" }
    function status(): string { return service.statusSummary() }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    tooltipText: root.tooltipSummary()
    iconComponent: Component {
      Item {
        DshIcon {
          x: (parent.width - width) / 2
          y: (parent.height - height) / 2
          iconSize: button.iconSize
          color: service.activeCount > 0 ? root.barForeground : Qt.darker(root.barForeground, 1.55)
          activeColor: root.barAccent
          active: service.activeCount > 0
          busy: service.busy
          activeCount: service.activeCount
        }
      }
    }
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) root.quickOpenDefault()
      else if (buttonCode === Qt.MiddleButton) service.refresh()
      else root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(396))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(560))

    content: PanelKeyCatcher {
      id: keyCatcher
      implicitHeight: mainColumn.implicitHeight
      anchors.fill: parent
      blocked: root.loginTargetId !== ""

      onMoveRequested: function(dx, dy) {
        if (dy !== 0) {
          root.moveCursor(dy)
        } else if (dx !== 0) {
          var t = root.selectedTarget()
          if (t) {
            if (dx > 0) root.expandedTargetId = t.id
            else if (root.expandedTargetId === t.id) root.expandedTargetId = ""
          }
        }
      }

      onActivateRequested: {
        var t = root.selectedTarget()
        if (t) root.openTarget(t)
      }

      onCloseRequested: {
        if (root.loginTargetId !== "") {
          root.cancelLogin()
        } else if (root.expandedTargetId !== "") {
          root.expandedTargetId = ""
        } else {
          root.close()
        }
      }

      onTabRequested: function(direction) {
        root.switchPanel(direction)
      }

      onTextKey: function(t) {
        var target = root.selectedTarget()
        if (t === " ") {
          if (target) root.toggleExpand(target.id)
        } else if (t === "s" || t === "S") {
          if (target) root.toggleTarget(target)
        } else if (t === "l" || t === "L") {
          if (target) root.openLogs(target)
        } else if (t === "t" || t === "T") {
          if (target && target.kind === "remote") root.beginLogin(target)
        } else if (t === "r" || t === "R") {
          service.refresh()
        } else if (t === "u" || t === "U") {
          root.updateLocal()
        }
      }

      Flickable {
        id: panelFlick
        anchors.fill: parent
        contentWidth: width
        contentHeight: mainColumn.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.VerticalFlick
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
          id: mainColumn
          width: panelFlick.width
          spacing: Style.space(10)

          // ---- Hero Header ----
          PanelHero {
            id: hero
            width: parent.width
            title: strings.t("title")
            meta: service.configured ? "" : strings.t("meta.empty")
            foreground: root.foreground
            fontFamily: root.fontFamily
            iconOpacity: service.activeCount > 0 ? 1.0 : 0.7
            iconComponent: Component {
              DshIcon {
                iconSize: Style.font.display
                color: root.foreground
                activeColor: root.barAccent
                active: service.activeCount > 0
                busy: service.busy
                activeCount: service.activeCount
              }
            }
            trailingControl: Component {
              PanelActionButton {
                iconText: "󰑐"
                tooltipText: strings.t("action.refresh")
                foreground: root.foreground
                fontFamily: root.fontFamily
                bordered: true
                enabled: !service.refreshing
                onClicked: service.refresh()
              }
            }
          }

          // ---- Live Status / Error Banner ----
          BorderSurface {
            id: bannerBox
            visible: service.statusBanner !== ""
            width: parent.width
            implicitHeight: bannerRow.implicitHeight + Style.space(12)
            radius: Style.cornerRadius
            color: service.bannerIsError
              ? Style.hoverFillFor(root.urgent, root.urgent)
              : Style.selectedFillFor(root.foreground, Commons.Color.accent)
            borderSpec: Border.controlSpec(
              service.bannerIsError ? "focus" : "selected",
              service.bannerIsError ? root.urgent : root.foreground,
              service.bannerIsError ? root.urgent : Commons.Color.accent
            )

            RowLayout {
              id: bannerRow
              anchors.fill: parent
              anchors.margins: Style.space(6)
              spacing: Style.space(8)

              Text {
                Layout.fillWidth: true
                textFormat: Text.PlainText
                text: service.statusBanner
                color: service.bannerIsError ? root.urgent : root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
                wrapMode: Text.WordWrap
              }

              PanelActionButton {
                visible: !service.busy
                iconText: "✕"
                foreground: service.bannerIsError ? root.urgent : root.foreground
                fontFamily: root.fontFamily
                size: Style.space(20)
                onClicked: service.clearBanner()
              }
            }
          }

          PanelSeparator {
            width: parent.width
          }

          // ---- Targets Section ----
          PanelSectionHeader {
            width: parent.width
            text: strings.t("section.targets")
            foreground: root.foreground
            fontFamily: root.fontFamily
          }

          Column {
            id: targetList
            width: parent.width
            spacing: Style.space(6)

            Repeater {
              model: service.targets

              delegate: CursorSurface {
                id: card
                required property var modelData
                required property int index

                readonly property bool isActive: service.isTargetActive(modelData)
                readonly property bool isBusy: service.isTargetBusy(modelData.id)
                readonly property bool isExpanded: root.expandedTargetId === modelData.id
                readonly property bool isLoginOpen: root.loginTargetId === modelData.id
                readonly property color accentDotColor: root.badgeColorFor(modelData)

                width: targetList.width
                implicitHeight: cardColumn.implicitHeight + Style.space(16)
                foreground: root.foreground
                accent: modelData.color || Commons.Color.accent
                bordered: true
                current: isActive
                hasCursor: root.cursorActive && root.cursorIndex === index

                Column {
                  id: cardColumn
                  anchors.left: parent.left
                  anchors.right: parent.right
                  anchors.top: parent.top
                  anchors.margins: Style.space(8)
                  spacing: Style.space(8)

                  // ---- Primary Row ----
                  RowLayout {
                    width: parent.width
                    spacing: Style.space(8)

                    // Clickable body area: opens the webapp
                    Item {
                      Layout.fillWidth: true
                      implicitHeight: infoRow.implicitHeight

                      RowLayout {
                        id: infoRow
                        anchors.fill: parent
                        spacing: Style.space(10)

                        // Status beacon dot
                        Item {
                          width: Style.space(12)
                          height: Style.space(12)
                          Layout.alignment: Qt.AlignVCenter

                          Rectangle {
                            id: statusDot
                            anchors.centerIn: parent
                            width: Style.space(9)
                            height: width
                            radius: width / 2
                            color: card.isActive || modelData.state === "failed" ? card.accentDotColor : "transparent"
                            border.width: Math.max(1.5, Style.space(1.5))
                            border.color: card.accentDotColor
                            opacity: 1.0

                            SequentialAnimation {
                              running: card.isBusy || modelData.state === "starting"
                              loops: Animation.Infinite
                              onRunningChanged: if (!running) statusDot.opacity = 1.0
                              NumberAnimation { target: statusDot; property: "opacity"; to: 0.3; duration: Style.duration(420); easing.type: Easing.OutCubic }
                              NumberAnimation { target: statusDot; property: "opacity"; to: 1.0; duration: Style.duration(420); easing.type: Easing.OutCubic }
                            }
                          }
                        }

                        // Target labels
                        Column {
                          Layout.fillWidth: true
                          spacing: Style.space(2)

                          Row {
                            width: parent.width
                            spacing: Style.space(6)

                            Text {
                              textFormat: Text.PlainText
                              text: String(modelData.label || modelData.id)
                              color: root.foreground
                              font.family: root.fontFamily
                              font.pixelSize: Style.font.body
                              font.bold: true
                              elide: Text.ElideRight
                            }

                            // Status pill
                            BorderSurface {
                              anchors.verticalCenter: parent.verticalCenter
                              implicitWidth: badgeTxt.implicitWidth + Style.space(8)
                              implicitHeight: badgeTxt.implicitHeight + Style.space(2)
                              radius: Style.cornerRadius
                              color: "transparent"
                              borderSpec: Border.flat(card.accentDotColor, 1)

                              Text {
                                id: badgeTxt
                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: root.badgeTextFor(modelData)
                                color: card.accentDotColor
                                font.family: root.fontFamily
                                font.pixelSize: Math.max(9, Style.font.caption - 1)
                                font.bold: true
                              }
                            }

                            // Auto-start pill
                            BorderSurface {
                              visible: !!modelData.enabled
                              anchors.verticalCenter: parent.verticalCenter
                              implicitWidth: autoTxt.implicitWidth + Style.space(6)
                              implicitHeight: autoTxt.implicitHeight + Style.space(2)
                              radius: Style.cornerRadius
                              color: "transparent"
                              borderSpec: Border.flat(root.dim, 1)

                              Text {
                                id: autoTxt
                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: strings.t("badge.autostart")
                                color: root.dim
                                font.family: root.fontFamily
                                font.pixelSize: Math.max(9, Style.font.caption - 1)
                                font.bold: true
                              }
                            }
                          }

                          Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: String(modelData.detail || "") + " · :" + String(modelData.port)
                            color: root.dim
                            font.family: root.fontFamily
                            font.pixelSize: Style.font.caption
                            elide: Text.ElideRight
                          }
                        }
                      }

                      MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onEntered: {
                          root.cursorActive = true
                          root.cursorIndex = card.index
                        }
                        onClicked: root.openTarget(modelData)
                      }
                    }

                    // Expand / Collapse actions button
                    PanelActionButton {
                      iconText: card.isExpanded ? "󰅃" : "󰅀"
                      tooltipText: card.isExpanded ? strings.t("action.collapse") : strings.t("action.expand")
                      foreground: root.foreground
                      fontFamily: root.fontFamily
                      onClicked: root.toggleExpand(modelData.id)
                    }

                    // Power toggle switch
                    ToggleSwitch {
                      checked: card.isActive
                      busy: card.isBusy || service.busy
                      foreground: root.foreground
                      accent: modelData.color || Commons.Color.accent
                      trackHeight: Style.space(18)
                      cursorRing: false
                      onToggled: root.toggleTarget(modelData)
                    }
                  }

                  // ---- Expandable Action Drawer ----
                  Column {
                    id: drawer
                    visible: card.isExpanded
                    width: parent.width
                    spacing: Style.space(8)
                    opacity: card.isExpanded ? 1.0 : 0.0

                    Behavior on opacity {
                      NumberAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic }
                    }

                    PanelSeparator {
                      width: parent.width
                    }

                    Flow {
                      width: parent.width
                      spacing: Style.space(6)

                      ActionChip {
                        visible: modelData.kind === "remote"
                        label: strings.t("action.login")
                        iconText: "󰌋"
                        highlighted: card.isLoginOpen
                        enabled: !service.busy
                        onClicked: {
                          if (card.isLoginOpen) root.cancelLogin()
                          else root.beginLogin(modelData)
                        }
                      }

                      ActionChip {
                        label: strings.t("action.logs")
                        iconText: "󰆍"
                        enabled: !service.busy
                        onClicked: root.openLogs(modelData)
                      }

                      ActionChip {
                        label: strings.t("action.autostart")
                        iconText: modelData.enabled ? "󰄬" : "󰔟"
                        highlighted: !!modelData.enabled
                        enabled: !service.busy
                        onClicked: root.toggleAutostart(modelData)
                      }

                      ActionChip {
                        visible: modelData.kind === "local"
                        label: service.version !== "" ? strings.t("action.update") + " · v" + service.version : strings.t("action.update")
                        iconText: "󰚰"
                        enabled: !service.busy
                        onClicked: root.updateLocal()
                      }

                      ActionChip {
                        visible: !!modelData.managedService
                        label: strings.t("action.serviceLogs")
                        iconText: "󰒍"
                        enabled: !service.busy
                        onClicked: root.openServiceLogs(modelData)
                      }

                      ActionChip {
                        visible: !!modelData.managedService
                        label: strings.t("action.stopService")
                        iconText: "󰓛"
                        danger: true
                        enabled: !service.busy
                        onClicked: root.stopRemoteService(modelData)
                      }
                    }

                    // ---- Inline Masked Login Token Input (replaces zenity!) ----
                    Column {
                      visible: card.isLoginOpen
                      width: parent.width
                      spacing: Style.space(4)

                      RowLayout {
                        width: parent.width
                        spacing: Style.space(4)

                        TextField {
                          id: tokenField
                          Layout.fillWidth: true
                          placeholderText: strings.t("login.placeholder")
                          password: true
                          revealed: root.loginRevealed
                          verticalPadding: Style.space(4)
                          foreground: root.foreground
                          accent: modelData.color || Commons.Color.accent
                          text: root.loginDraft
                          onTextChanged: if (card.isLoginOpen) root.loginDraft = text
                          onAccepted: root.submitLogin(modelData)
                          Keys.onEscapePressed: root.cancelLogin()

                          Connections {
                            target: root
                            function onLoginTargetIdChanged() {
                              if (root.loginTargetId === modelData.id) {
                                Qt.callLater(function() { tokenField.forceActiveFocus() })
                              }
                            }
                          }
                        }

                        PanelActionButton {
                          iconText: root.loginRevealed ? "󰈉" : "󰈈"
                          tooltipText: root.loginRevealed ? strings.t("login.hide") : strings.t("login.show")
                          foreground: root.foreground
                          fontFamily: root.fontFamily
                          bordered: true
                          onClicked: root.loginRevealed = !root.loginRevealed
                        }

                        PanelActionButton {
                          iconText: "󰄬"
                          tooltipText: strings.t("login.submit")
                          foreground: root.foreground
                          hoverColor: modelData.color || Commons.Color.accent
                          fontFamily: root.fontFamily
                          bordered: true
                          enabled: root.loginDraft.trim() !== "" && !service.busy
                          onClicked: root.submitLogin(modelData)
                        }

                        PanelActionButton {
                          iconText: "✕"
                          tooltipText: strings.t("login.cancel")
                          foreground: root.foreground
                          fontFamily: root.fontFamily
                          bordered: true
                          onClicked: root.cancelLogin()
                        }
                      }

                      Text {
                        width: parent.width
                        textFormat: Text.PlainText
                        text: strings.t("login.hint")
                        color: root.fainter
                        font.family: root.fontFamily
                        font.pixelSize: Math.max(9, Style.font.caption - 1)
                        wrapMode: Text.WordWrap
                      }
                    }
                  }
                }
              }
            }
          }

          // ---- Keyboard Hints Footer ----
          Text {
            visible: service.configured && service.targets.length > 0
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("footer.keys")
            color: root.fainter
            font.family: root.fontFamily
            font.pixelSize: Math.max(9, Style.font.caption - 1)
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            topPadding: Style.space(2)
          }
        }
      }
    }
  }

  component ActionChip: BorderSurface {
    id: chip
    property string label: ""
    property string iconText: ""
    property bool highlighted: false
    property bool danger: false

    signal clicked()

    readonly property color chipAccent: danger ? root.urgent : Commons.Color.accent
    readonly property bool hot: chipMouse.containsMouse && chip.enabled

    implicitWidth: chipRow.implicitWidth + Style.space(14)
    implicitHeight: chipRow.implicitHeight + Style.space(8)
    radius: Style.cornerRadius
    color: chip.hot
      ? Style.hoverFillFor(chip.danger ? root.urgent : root.foreground, chipAccent)
      : (chip.highlighted ? Style.selectedFillFor(root.foreground, chipAccent) : Style.normalFillFor(root.foreground, chipAccent))
    borderSpec: Border.controlSpec(
      chip.hot ? "hover-cursor" : (chip.highlighted ? "selected" : "normal"),
      chip.danger ? root.urgent : root.foreground,
      chipAccent
    )
    opacity: chip.enabled ? 1.0 : 0.45

    Behavior on color { ColorAnimation { duration: Style.duration(80) } }

    Row {
      id: chipRow
      anchors.centerIn: parent
      spacing: Style.space(5)

      Text {
        visible: chip.iconText !== ""
        textFormat: Text.PlainText
        text: chip.iconText
        color: chip.danger ? root.urgent : (chip.highlighted ? Commons.Color.accent : root.foreground)
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        anchors.verticalCenter: parent.verticalCenter
      }

      Text {
        textFormat: Text.PlainText
        text: chip.label
        color: chip.danger ? root.urgent : root.foreground
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: chip.highlighted
        anchors.verticalCenter: parent.verticalCenter
      }
    }

    MouseArea {
      id: chipMouse
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: chip.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
      enabled: chip.enabled
      onClicked: chip.clicked()
    }
  }
}
