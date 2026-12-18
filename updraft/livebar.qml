// The Live bar: a small strip that stays up while Live is on. It says what Live is doing
// and is the one part of the overlay you can click: Stop, and Off.
// Loaded by updraft/fx.py; talks to the app through `bridge`.
import QtQuick
import QtQuick.Window

Window {
    id: bar
    property bool on: false
    property string phase: "listening"
    property string mode: "drive"
    readonly property string cn: "Microsoft YaHei UI"
    function tr(zh, en) { return bridge.lang === "zh" ? zh : en }
    readonly property color tint: ({ hearing: "#ff5c7a", thinking: "#7aa2ff", working: "#39d0b8",
                                     stopped: "#ffb000", connecting: "#8f98ad" })[phase] || (phase.indexOf("hold:") === 0 ? "#8f98ad" : "#39d0b8")
    readonly property bool holdMode: phase.indexOf("hold:") === 0
    readonly property string word: holdMode ? tr("按住 " + phase.slice(5) + " 说话", "Hold " + phase.slice(5) + " to talk") : ({
        connecting: tr("连接中…", "Connecting…"), listening: tr("在听，直接说", "Listening: just talk"),
        hearing: tr("正在听你说", "Hearing you"), thinking: tr("思考中", "Thinking"),
        working: tr("执行中", "Working"), stopped: tr("已停止，说话继续", "Stopped: talk to go on") })[phase] || ""

    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    color: "transparent"
    width: row.implicitWidth + 28; height: 46
    x: Screen.virtualX + (Screen.width - width) / 2
    y: Screen.virtualY + 44
    visible: false

    Connections {
        target: bridge
        function onLive(isOn, phase, mode) {
            bar.phase = phase; bar.mode = mode; bar.on = isOn
            if (isOn) { bar.visible = true } else { hideLater.restart() }
        }
    }
    Timer { id: hideLater; interval: 260; onTriggered: if (!bar.on) bar.visible = false }

    Rectangle {
        anchors.fill: parent; radius: 23
        opacity: bar.on ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        gradient: Gradient { GradientStop { position: 0; color: "#f21b1e2b" } GradientStop { position: 1; color: "#f20e1016" } }
        border.width: 1; border.color: Qt.rgba(bar.tint.r, bar.tint.g, bar.tint.b, 0.55)

        Row {
            id: row
            x: 14; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            Item {
                width: 14; height: 14; anchors.verticalCenter: parent.verticalCenter
                Rectangle {
                    id: pulse
                    anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: bar.tint
                    SequentialAnimation on scale {
                        running: bar.on && bar.phase !== "stopped"; loops: Animation.Infinite
                        NumberAnimation { to: 1.35; duration: 700; easing.type: Easing.InOutQuad }
                        NumberAnimation { to: 1.0; duration: 700; easing.type: Easing.InOutQuad }
                    }
                }
            }
            Text { text: "Live"; color: "#eef0f5"; font.family: bar.cn; font.pixelSize: 14; font.bold: true
                   anchors.verticalCenter: parent.verticalCenter }
            Text { text: bar.word; color: bar.tint; font.family: bar.cn; font.pixelSize: 14
                   anchors.verticalCenter: parent.verticalCenter }
            Rectangle {
                width: chip.implicitWidth + 14; height: 20; radius: 10; color: "transparent"
                border.width: 1; border.color: "#4a5268"; anchors.verticalCenter: parent.verticalCenter
                Text { id: chip; anchors.centerIn: parent; text: bar.mode.toUpperCase(); color: "#aab2c5"
                       font.family: "Consolas"; font.pixelSize: 10; font.bold: true }
            }
            Item { width: 2; height: 1 }
            Pill { label: bar.tr("■ 停止", "■ Stop"); tone: "#ffb000"; onClicked: bridge.liveButton("stop") }
            Pill { label: bar.tr("关闭 Live", "Off"); tone: "#8f98ad"; onClicked: bridge.liveButton("off") }
        }
    }

    component Pill: Rectangle {
        id: pill
        property string label: ""
        property color tone: "#39d0b8"
        signal clicked()
        width: pillText.implicitWidth + 24; height: 28; radius: 14
        anchors.verticalCenter: parent ? parent.verticalCenter : undefined
        color: area.pressed ? Qt.rgba(tone.r, tone.g, tone.b, 0.45) : area.containsMouse ? Qt.rgba(tone.r, tone.g, tone.b, 0.28)
                                                                                         : Qt.rgba(tone.r, tone.g, tone.b, 0.14)
        border.width: 1; border.color: Qt.rgba(tone.r, tone.g, tone.b, 0.7)
        Text { id: pillText; anchors.centerIn: parent; text: pill.label; color: "#f2f3f5"
               font.family: bar.cn; font.pixelSize: 13; font.bold: true }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: pill.clicked() }
    }
}
