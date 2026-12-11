import QtQuick
import qs.Commons
import qs.Commons as Commons

// Crisp geometric emblem for DeepSeek Harness: a rounded terminal frame with
// a live beacon dot that glows when any target is running and pulses while busy.
Item {
  id: root

  property real iconSize: Style.font.icon
  property color color: Commons.Color.foreground
  property color activeColor: Commons.Color.accent
  property bool active: false
  property bool busy: false
  property int activeCount: 0

  width: iconSize
  height: iconSize
  implicitWidth: iconSize
  implicitHeight: iconSize

  readonly property real stroke: Math.max(1.2, iconSize * 0.11)
  readonly property real radius: Math.max(2, iconSize * 0.22)

  // Outer terminal frame
  Rectangle {
    anchors.fill: parent
    radius: root.radius
    color: "transparent"
    border.width: root.stroke
    border.color: root.color
    opacity: root.active ? 1.0 : 0.65

    Behavior on opacity {
      NumberAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic }
    }
  }

  // Prompt chevron ">" drawn as two crisp strokes
  Item {
    anchors.left: parent.left
    anchors.leftMargin: Math.round(root.iconSize * 0.22)
    anchors.verticalCenter: parent.verticalCenter
    width: Math.max(4, root.iconSize * 0.30)
    height: Math.max(5, root.iconSize * 0.42)

    Rectangle {
      width: parent.width
      height: root.stroke
      radius: height / 2
      color: root.active ? root.activeColor : root.color
      opacity: root.active ? 1.0 : 0.72
      y: parent.height * 0.25 - height / 2
      rotation: 34
      transformOrigin: Item.Center
    }

    Rectangle {
      width: parent.width
      height: root.stroke
      radius: height / 2
      color: root.active ? root.activeColor : root.color
      opacity: root.active ? 1.0 : 0.72
      y: parent.height * 0.75 - height / 2
      rotation: -34
      transformOrigin: Item.Center
    }
  }

  // Live status node (bottom-right inside the frame)
  Rectangle {
    id: beacon
    width: Math.max(2.5, root.iconSize * 0.22)
    height: width
    radius: width / 2
    anchors.right: parent.right
    anchors.rightMargin: Math.round(root.iconSize * 0.20)
    anchors.bottom: parent.bottom
    anchors.bottomMargin: Math.round(root.iconSize * 0.22)
    color: root.active ? root.activeColor : root.color
    opacity: root.active ? 1.0 : 0.35

    SequentialAnimation {
      running: root.busy
      loops: Animation.Infinite
      onRunningChanged: if (!running) beacon.opacity = Qt.binding(function() { return root.active ? 1.0 : 0.35 })
      NumberAnimation { target: beacon; property: "opacity"; to: 0.25; duration: Style.duration(450); easing.type: Easing.OutCubic }
      NumberAnimation { target: beacon; property: "opacity"; to: 1.0; duration: Style.duration(450); easing.type: Easing.OutCubic }
    }
  }
}
