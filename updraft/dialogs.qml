// The two small windows that need an answer: "may I?" and "what should I do?".
// Loaded by updraft/fx.py; talks to the app through `bridge`.
import QtQuick
import QtQuick.Window
import QtQuick.Effects

QtObject {
    id: dialogs
    readonly property string cn: "Microsoft YaHei UI"

    component Card: Item {
        id: card
        property bool shownIn: false
        property color accent: "#7aa2ff"
        default property alias content: inner.data
        property alias innerHeight: inner.height
        opacity: shownIn ? 1 : 0
        scale: shownIn ? 1 : 0.94
        transform: Translate { y: card.shownIn ? 0 : 18
                               Behavior on y { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } } }
        Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: 300; easing.type: Easing.OutBack; easing.overshoot: 1.2 } }
        Rectangle {
            id: plate
            anchors.fill: parent; radius: 20
            gradient: Gradient { GradientStop { position: 0; color: "#fa1b1e2b" } GradientStop { position: 1; color: "#fa0e1016" } }
            border.width: 1; border.color: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.45)
            layer.enabled: true
            layer.effect: MultiEffect { shadowEnabled: true; shadowColor: card.accent; shadowOpacity: 0.5; shadowBlur: 1.0
                                        blurMax: 44; shadowVerticalOffset: 4 }
        }
        Item {      // moving accent strip along the top edge
            x: 20; width: parent.width - 40; height: 3; clip: true
            Rectangle {
                width: parent.width * 2; height: 3
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.00; color: "#39d0b8" } GradientStop { position: 0.25; color: "#7aa2ff" }
                    GradientStop { position: 0.50; color: "#39d0b8" } GradientStop { position: 0.75; color: "#7aa2ff" }
                    GradientStop { position: 1.00; color: "#39d0b8" }
                }
                NumberAnimation on x { from: -plate.width + 40; to: 0; duration: 2600; loops: Animation.Infinite; running: card.shownIn }
            }
        }
        Item { id: inner; x: 28; y: 24; width: parent.width - 56 }
    }

    component Btn: Rectangle {
        id: btn
        property string label: ""
        property bool primary: false
        property color tone: "#39d0b8"
        signal clicked()
        width: Math.max(128, btnText.implicitWidth + 44); height: 40; radius: 12
        color: primary ? (area.pressed ? Qt.darker(tone, 1.25) : area.containsMouse ? Qt.lighter(tone, 1.12) : tone)
                       : (area.pressed ? "#2d3345" : area.containsMouse ? "#262b3a" : "#1c2030")
        border.width: primary ? 0 : 1; border.color: "#353c52"
        scale: area.pressed ? 0.96 : 1
        Behavior on color { ColorAnimation { duration: 130 } }
        Behavior on scale { NumberAnimation { duration: 110 } }
        Text { id: btnText; anchors.centerIn: parent; text: btn.label; color: btn.primary ? "#08110f" : "#dfe4ee"
               font.family: dialogs.cn; font.pixelSize: 15; font.bold: btn.primary }
        MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: btn.clicked() }
    }

    // ------------------------------------------------------------ may I?
    property Window confirmWin: Window {
        id: cw
        property int reqId: 0
        property bool pending: false
        property string question: ""
        property string yesText: ""
        property string noText: ""
        property string noteTpl: ""
        property real total: 30
        property real left: 30
        flags: Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        color: "transparent"
        width: 640; height: cCard.height + 70
        x: Screen.virtualX + (Screen.width - width) / 2
        y: Screen.virtualY + Math.max(40, Screen.height - height - 190)

        function open(id, q, yes, no, timeout, title, tpl) {
            if (pending) answer(false)
            hideLater.stop()
            reqId = id; question = q; yesText = yes; noText = no; noteTpl = tpl; cw.title = title
            total = Math.max(1, timeout); left = total; pending = true
            cCard.shownIn = false; visible = true; cCard.shownIn = true
            countdown.restart(); bridge.toFront(cw, false)
        }
        function answer(ok) {
            if (!pending) return
            pending = false; countdown.stop()
            bridge.letGo(cw)                 // before the answer: what Updraft types next must not land here
            bridge.confirmAnswer(reqId, ok)
            cCard.shownIn = false; hideLater.restart()
        }
        onClosing: function(close) { answer(false) }
        Timer { id: hideLater; interval: 230; onTriggered: cw.visible = false }
        NumberAnimation { id: countdown; target: cw; property: "left"; from: cw.total; to: 0; duration: cw.total * 1000
                          onFinished: cw.answer(false) }
        Shortcut { sequence: "Esc"; onActivated: cw.answer(false) }

        Card {
            id: cCard
            x: 35; y: 30; width: parent.width - 70; height: innerHeight + 48
            accent: "#ffb000"
            Column {
                id: cCol
                width: parent.width; spacing: 14
                onHeightChanged: parent.height = height
                Row {
                    spacing: 10
                    Rectangle { width: 22; height: 22; radius: 11; color: "#ffb000"; anchors.verticalCenter: parent.verticalCenter
                                Text { anchors.centerIn: parent; text: "!"; color: "#0e1016"; font.pixelSize: 15; font.bold: true } }
                    Text { text: cw.title; color: "#ffcf66"; font.family: dialogs.cn; font.pixelSize: 15; font.bold: true }
                }
                Text { width: parent.width; text: cw.question; color: "#f2f3f5"; wrapMode: Text.Wrap; lineHeight: 1.25
                       font.family: dialogs.cn; font.pixelSize: 17 }
                Item {
                    width: parent.width; height: 20
                    Rectangle { y: 16; width: parent.width; height: 3; radius: 1.5; color: "#262b3a" }
                    Rectangle { y: 16; width: parent.width * cw.left / cw.total; height: 3; radius: 1.5; color: "#ffb000" }
                    Text { text: cw.noteTpl.replace("%1", Math.ceil(cw.left)); color: "#8a93a8"; font.family: dialogs.cn; font.pixelSize: 12 }
                }
                Row {
                    anchors.right: parent.right; spacing: 12
                    Btn { label: cw.noText; onClicked: cw.answer(false) }
                    Btn { label: cw.yesText; primary: true; onClicked: cw.answer(true) }
                }
            }
        }
    }

    // ------------------------------------------------------------ what should I do?
    property Window askWin: Window {
        id: aw
        property string prompt: ""
        property string hint: ""
        flags: Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        color: "transparent"
        width: 760; height: aCard.height + 70
        x: Screen.virtualX + (Screen.width - width) / 2
        y: Screen.virtualY + Math.max(40, Screen.height - height - 190)

        function open(title, promptText, hintText) {
            awHide.stop()
            aw.title = title; prompt = promptText; hint = hintText; box.text = ""
            aCard.shownIn = false; visible = true; aCard.shownIn = true
            bridge.toFront(aw, false); box.forceActiveFocus()
        }
        function shut() { aCard.shownIn = false; awHide.restart() }
        function send() {
            var t = box.text.trim()
            if (t) { visible = false; aCard.shownIn = false; bridge.askSend(t) } else shut()
        }
        onClosing: function(close) { aCard.shownIn = false }
        Timer { id: awHide; interval: 230; onTriggered: aw.visible = false }
        Shortcut { sequence: "Esc"; onActivated: aw.shut() }

        Card {
            id: aCard
            x: 35; y: 30; width: parent.width - 70; height: innerHeight + 48
            accent: "#7aa2ff"
            Column {
                width: parent.width; spacing: 12
                onHeightChanged: parent.height = height
                Item {
                    width: parent.width; height: 24
                    Text { text: aw.prompt; color: "#f2f3f5"; font.family: dialogs.cn; font.pixelSize: 16; font.bold: true
                           anchors.verticalCenter: parent.verticalCenter }
                    // The keyboard may not reach this window (macOS can refuse to hand it over): the mouse always can close it.
                    Rectangle {
                        id: closeBox
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        width: 28; height: 28; radius: 14
                        color: closeArea.containsMouse ? "#3a4158" : "#232838"
                        Text { anchors.centerIn: parent; text: "✕"; color: "#c9d0e0"; font.pixelSize: 13 }
                        MouseArea { id: closeArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: aw.shut() }
                    }
                }
                Rectangle {
                    width: parent.width; height: 48; radius: 12; color: "#161a26"
                    border.width: 1; border.color: box.activeFocus ? "#7aa2ff" : "#30364a"
                    Behavior on border.color { ColorAnimation { duration: 160 } }
                    TextInput {
                        id: box
                        anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16
                        verticalAlignment: TextInput.AlignVCenter; clip: true
                        color: "#f2f3f5"; selectionColor: "#3d5aa8"; selectByMouse: true
                        font.family: dialogs.cn; font.pixelSize: 17
                        Keys.onReturnPressed: aw.send()
                        Keys.onEnterPressed: aw.send()
                        Keys.onEscapePressed: aw.shut()
                    }
                }
                Text { text: aw.hint; color: "#8a93a8"; font.family: dialogs.cn; font.pixelSize: 12 }
            }
        }
    }

    property Connections link: Connections {
        target: bridge
        function onConfirm(id, q, yes, no, timeout, title, tpl) { cw.open(id, q, yes, no, timeout, title, tpl) }
        function onAsk(title, prompt, hint) { aw.open(title, prompt, hint) }
    }
}
