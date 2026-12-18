// The animated layer: edge glow, voice capsule and record panel, drawn by the
// graphics card in one transparent, click-through, full-screen window.
// Driven by updraft/fx.py through the `bridge` object.
import QtQuick
import QtQuick.Window
import QtQuick.Effects
import QtQuick.Shapes

Window {
    id: root
    visible: false
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
           | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
    x: Screen.virtualX; y: Screen.virtualY
    width: Screen.width; height: Screen.height - 1      // one pixel short: not treated as a full-screen app

    // ------------------------------------------------------------ shared state
    property string lang: "zh"
    property real panelSeconds: 60
    property bool glowOn: true
    property string state_: "idle"        // listening | thinking | working | paused | error | done | idle
    property string statusText: ""
    property var spec: []
    property real level: 0
    property real phase: 0
    NumberAnimation on phase { from: 0; to: 6.2832; duration: 2000; loops: Animation.Infinite
                               running: capsule.visible || panel.visible }

    // Shown only while something is on screen, so an idle Updraft costs nothing and
    // never sits on top of a full-screen game.
    property bool busy: glow.visible || capsule.visible || panel.visible || capsule.shown || panel.shown
                        || dot.visible || dot.shown || say.visible || say.shown || inks.count > 0
    onBusyChanged: if (busy) { idleOff.stop(); root.visible = true } else idleOff.restart()
    Timer { id: idleOff; interval: 400; onTriggered: if (!root.busy) root.visible = false }

    readonly property string cn: "Microsoft YaHei UI"
    readonly property var stateColor: ({ listening: "#ff5c7a", thinking: "#7aa2ff", working: "#39d0b8",
                                         paused: "#ffb000", error: "#ff5c5c", done: "#52c41a", idle: "#8f98ad" })
    function tr(zh, en) { return lang === "zh" ? zh : en }
    function word(s) {
        return { listening: tr("正在听", "Listening"), thinking: tr("思考中", "Thinking"),
                 working: tr("执行中", "Working"), paused: tr("等待你", "Waiting for you"),
                 error: tr("出错了", "Problem"), done: tr("完成", "Done") }[s] || ""
    }
    function isBad(o) { return /^\s*(refused|error|failed|not understood|you said no|stopped)/i.test(o) }

    Connections {
        target: bridge
        function onConfig(l, secs, glow) { root.lang = l; root.panelSeconds = secs; root.glowOn = glow }
        function onLive(isOn, phase, mode) { root.liveOn = isOn }
        function onSpectrum(v, lv) { root.spec = v; root.level = lv }
        function onStatus(s, t) {
            if (s === "idle") { capsule.shown = false; return }
            root.state_ = s; root.statusText = t
            capsule.shown = true
            capHide.interval = (s === "done" || s === "error" || s === "paused") ? 7000 : 180000
            capHide.restart()
            if (s === "done" || s === "error") { dotHide.interval = 4000; dotHide.restart() }
        }
        function onFeed(kind, text) { panel.feed(kind, text) }
        function onDot(px, py, label) { dot.go(px / root.dpr, py / root.dpr, label) }
        function onSay(text) { say.speak(text) }
        function onInk(kind, c, label) { inkLayer.add(kind, c, label) }
        function onClearInk() { inkLayer.wipe(); say.shown = false }
    }
    readonly property real dpr: Screen.devicePixelRatio
    property bool liveOn: false      // Live keeps listening: nothing is held down, so nothing is "let go"
    Timer { id: capHide; onTriggered: capsule.shown = false }

    // Lay out every font and symbol once at start-up. The first use of a font, or of a symbol
    // that has to come from another font, costs about 0.2 s, which would be a visible hitch
    // when the first step appears.
    Item {
        visible: false
        Text { text: "open click type key #0123456789 -> \"abc\""; font.family: "Consolas"; font.pixelSize: 13 }
        Text { text: "0:00 1.5s"; font.family: "Consolas"; font.pixelSize: 17; font.bold: true }
        Text { text: "✓ ✕ ○ … opened 完成 步"; font.family: root.cn; font.pixelSize: 12 }
        Text { text: "✓ 完成 ✕ 未完成 · 秒 Done Not finished"; font.family: root.cn; font.pixelSize: 14; font.bold: true }
        Text { text: "回复 reply"; font.family: root.cn; font.pixelSize: 15 }
        Text { text: "打开 open 思考中"; font.family: root.cn; font.pixelSize: 16; font.bold: true }
        Text { text: "打开 open"; font.family: root.cn; font.pixelSize: 16 }
        Text { text: "✓✕!"; font.family: "Segoe UI"; font.pixelSize: 17; font.bold: true }
    }

    // ------------------------------------------------------------ edge glow
    Item {
        id: glow
        anchors.fill: parent
        property string mode: "off"          // off | hear | work | good | bad
        property real strength: mode === "off" ? 0 : (mode === "hear" ? 0.55 + 0.45 * Math.min(1, root.level * 5) : 1)
        opacity: root.glowOn ? strength : 0
        visible: opacity > 0.005
        Behavior on opacity { NumberAnimation { duration: glow.mode === "hear" ? 90 : 450; easing.type: Easing.OutCubic } }
        property var palette: ({
            hear: ["#ff465a", "#ff7ab6", "#ff965a", "#ff465a", "#ff7ab6", "#ff965a"],
            work: ["#39d0b8", "#7aa2ff", "#b37feb", "#ff7ab6", "#ffc460", "#7aa2ff"],
            good: ["#52dc6e", "#39d0b8", "#52dc6e", "#39d0b8", "#52dc6e", "#39d0b8"],
            bad:  ["#ff4646", "#ff8c3c", "#ff4646", "#ff8c3c", "#ff4646", "#ff8c3c"] })
        property var cur: palette[mode] || palette.work
        property color c0: cur[0]; property color c1: cur[1]; property color c2: cur[2]
        property color c3: cur[3]; property color c4: cur[4]; property color c5: cur[5]
        Behavior on c0 { ColorAnimation { duration: 500 } }  Behavior on c1 { ColorAnimation { duration: 500 } }
        Behavior on c2 { ColorAnimation { duration: 500 } }  Behavior on c3 { ColorAnimation { duration: 500 } }
        Behavior on c4 { ColorAnimation { duration: 500 } }  Behavior on c5 { ColorAnimation { duration: 500 } }
        property real angle: 0
        NumberAnimation on angle { from: 0; to: 360; duration: 7000; loops: Animation.Infinite; running: glow.visible }
        Timer { id: glowOff; interval: 1800; onTriggered: glow.mode = "off" }

        Shape {
            id: conic
            anchors.fill: parent
            visible: false
            layer.enabled: true
            ShapePath {
                strokeWidth: -1
                fillGradient: ConicalGradient {
                    centerX: glow.width / 2; centerY: glow.height / 2; angle: glow.angle
                    GradientStop { position: 0.000; color: glow.c0 }
                    GradientStop { position: 0.167; color: glow.c1 }
                    GradientStop { position: 0.333; color: glow.c2 }
                    GradientStop { position: 0.500; color: glow.c3 }
                    GradientStop { position: 0.667; color: glow.c4 }
                    GradientStop { position: 0.833; color: glow.c5 }
                    GradientStop { position: 1.000; color: glow.c0 }
                }
                startX: 0; startY: 0
                PathLine { x: glow.width; y: 0 }
                PathLine { x: glow.width; y: glow.height }
                PathLine { x: 0; y: glow.height }
                PathLine { x: 0; y: 0 }
            }
        }
        Image { id: edgeMask; anchors.fill: parent; source: maskUrl; visible: false; layer.enabled: true; smooth: true }
        MultiEffect { anchors.fill: parent; source: conic; maskEnabled: true; maskSource: edgeMask
                      maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
    }

    // ------------------------------------------------------------ marks on the screen (guide mode)
    Item {
        id: inkLayer
        anchors.fill: parent
        readonly property color ink: "#ffb000"
        property bool fading: false
        opacity: fading ? 0 : 1
        Behavior on opacity { NumberAnimation { duration: 280 } }
        ListModel { id: inks }
        Timer { id: inkHide; interval: 25000; onTriggered: inkLayer.wipe() }
        Timer { id: inkGone; interval: 300; onTriggered: { inks.clear(); inkLayer.fading = false } }
        function wipe() { if (inks.count > 0) { fading = true; inkGone.restart() } }
        function add(kind, c, label) {
            if (fading) { inkGone.stop(); inks.clear(); fading = false }
            var d = root.dpr
            inks.append({ kind: kind, x1: c[0] / d, y1: c[1] / d, x2: (c.length > 2 ? c[2] : c[0]) / d,
                          y2: (c.length > 3 ? c[3] : c[1]) / d, label: label })
            inkHide.restart()
        }
        Repeater {
            model: inks
            Item {
                id: mark
                anchors.fill: parent
                opacity: 0
                property real grow: 0.6
                Component.onCompleted: markIn.start()
                ParallelAnimation {
                    id: markIn
                    NumberAnimation { target: mark; property: "opacity"; to: 1; duration: 220 }
                    NumberAnimation { target: mark; property: "grow"; to: 1; duration: 420; easing.type: Easing.OutBack }
                }
                Rectangle {     // box
                    visible: kind === "box"
                    x: x1; y: y1; width: x2 - x1; height: y2 - y1; radius: 6; scale: 0.9 + 0.1 * mark.grow
                    color: "#14ffb000"; border.width: 4; border.color: inkLayer.ink
                }
                Rectangle {     // circle
                    visible: kind !== "box" && kind !== "arrow"
                    width: 60 * mark.grow; height: width; radius: width / 2; x: x1 - width / 2; y: y1 - width / 2
                    color: "#14ffb000"; border.width: 4; border.color: inkLayer.ink
                }
                Shape {         // arrow, drawn from its tail to its tip
                    id: arrow
                    visible: kind === "arrow"
                    anchors.fill: parent
                    property real a: Math.atan2(y2 - y1, x2 - x1)
                    property real ex: x1 + (x2 - x1) * Math.min(1, mark.grow)
                    property real ey: y1 + (y2 - y1) * Math.min(1, mark.grow)
                    ShapePath {
                        strokeColor: inkLayer.ink; strokeWidth: 5; fillColor: "transparent"
                        capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                        startX: x1; startY: y1
                        PathLine { x: arrow.ex; y: arrow.ey }
                        PathMove { x: arrow.ex - 24 * Math.cos(arrow.a - 0.45); y: arrow.ey - 24 * Math.sin(arrow.a - 0.45) }
                        PathLine { x: arrow.ex; y: arrow.ey }
                        PathLine { x: arrow.ex - 24 * Math.cos(arrow.a + 0.45); y: arrow.ey - 24 * Math.sin(arrow.a + 0.45) }
                    }
                }
                Rectangle {     // label
                    visible: label !== ""
                    property real lx: (kind === "box" || kind === "arrow") ? x1 : x1 + 36
                    property real ly: y1 - 8
                    x: Math.max(4, Math.min(lx, root.width - width - 4))
                    y: ly - height < 4 ? ly + 48 : ly - height
                    width: markText.width + 16; height: markText.height + 8; radius: 6; color: inkLayer.ink
                    Text { id: markText; x: 8; y: 4; text: label; color: "#111318"; wrapMode: Text.Wrap
                           width: Math.min(implicitWidth, 420); font.family: root.cn; font.pixelSize: 16; font.bold: true }
                }
            }
        }
    }

    // ------------------------------------------------------------ what Updraft says (guide mode)
    Rectangle {
        id: say
        property bool shown: false
        function speak(t) {
            t = t.trim()
            if (!t) { shown = false; return }
            sayText.text = t; shown = true
            sayHide.interval = Math.max(5000, t.length * 70); sayHide.restart()
        }
        Timer { id: sayHide; onTriggered: say.shown = false }
        anchors.horizontalCenter: parent.horizontalCenter
        width: sayText.width + 40; height: sayText.height + 26; radius: 16
        y: (shown ? root.height - 162 : root.height - 140) - height
        opacity: shown ? 1 : 0
        visible: opacity > 0.005
        color: "#f21b1e29"; border.width: 1; border.color: "#3a4160"
        Behavior on y { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 240 } }
        Text { id: sayText; anchors.centerIn: parent; color: "#f2f3f5"; wrapMode: Text.Wrap
               width: Math.min(implicitWidth, Math.min(720, root.width - 200)); horizontalAlignment: Text.AlignHCenter
               font.family: root.cn; font.pixelSize: 18 }
    }

    // ------------------------------------------------------------ the dot: where Updraft is about to act
    Item {
        id: dot
        property bool shown: false
        property bool arrived: true
        property string label: ""
        property color tint: root.state_ === "idle" ? "#39d0b8" : (root.stateColor[root.state_] || "#39d0b8")
        Behavior on tint { ColorAnimation { duration: 220 } }
        x: root.width / 2; y: root.height - 200
        opacity: shown ? 1 : 0
        visible: opacity > 0.005
        Behavior on opacity { NumberAnimation { duration: 220 } }
        Behavior on x { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: 340; easing.type: Easing.OutCubic } }
        Timer { id: dotHide; interval: 30000; onTriggered: dot.shown = false }
        Timer { id: dotArrive; interval: 330; onTriggered: { dot.arrived = true; ripple.restart() } }
        function go(px, py, text) {
            arrived = false
            label = text.length > 40 ? text.slice(0, 39) + "…" : text
            x = px; y = py; shown = true
            dotArrive.restart(); dotHide.interval = 30000; dotHide.restart()
        }
        Rectangle {     // ripple on arrival
            id: rippleRing
            anchors.centerIn: parent; width: 32; height: 32; radius: 16; color: "transparent"
            border.width: 2; border.color: dot.tint; opacity: 0
            ParallelAnimation {
                id: ripple
                NumberAnimation { target: rippleRing; property: "scale"; from: 1; to: 2.6; duration: 520; easing.type: Easing.OutCubic }
                NumberAnimation { target: rippleRing; property: "opacity"; from: 0.7; to: 0; duration: 520 }
            }
        }
        Rectangle { anchors.centerIn: parent; width: 32; height: 32; radius: 16; color: "transparent"
                    border.width: 3; border.color: dot.tint; scale: dot.arrived ? 1 : 0.7
                    Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack } } }
        Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: dot.tint }
        Rectangle {
            x: 24; y: 22; width: dotText.implicitWidth + 16; height: dotText.implicitHeight + 8; radius: 6; color: dot.tint
            opacity: dot.arrived && dot.label !== "" ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 180 } }
            Text { id: dotText; x: 8; y: 4; text: dot.label; color: "#111318"; font.family: root.cn; font.pixelSize: 13; font.bold: true }
        }
    }

    // ------------------------------------------------------------ voice capsule
    Item {
        id: capsule
        property bool shown: false
        property bool listening: root.state_ === "listening"
        property color tint: root.stateColor[root.state_] || "#8f98ad"
        Behavior on tint { ColorAnimation { duration: 260 } }
        width: body.width; height: 76
        anchors.horizontalCenter: parent.horizontalCenter
        y: shown ? root.height - 140 : root.height - 86
        opacity: shown ? 1 : 0
        scale: shown ? 1 : 0.9
        visible: opacity > 0.005
        Behavior on y { NumberAnimation { duration: 420; easing.type: Easing.OutBack; easing.overshoot: 1.4 } }
        Behavior on opacity { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }

        Rectangle {
            id: body
            height: 76; radius: 26
            anchors.horizontalCenter: parent.horizontalCenter
            width: capsule.listening ? 600
                   : Math.min(root.width - 300, 96 + wordText.implicitWidth + (detail.text ? 30 + detail.implicitWidth : 0) + 28)
            Behavior on width { NumberAnimation { duration: 360; easing.type: Easing.OutCubic } }
            gradient: Gradient {
                GradientStop { position: 0; color: "#f2181b27" }
                GradientStop { position: 1; color: "#f20c0e14" }
            }
            border.width: 1; border.color: Qt.rgba(capsule.tint.r, capsule.tint.g, capsule.tint.b, 0.38)
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true; shadowColor: capsule.tint; shadowBlur: 1.0; shadowOpacity: 0.55
                shadowVerticalOffset: 0; blurMax: 48
            }
            clip: false

            // orb
            Item {
                x: 18; width: 44; height: 44; anchors.verticalCenter: parent.verticalCenter
                Rectangle {       // halo
                    anchors.centerIn: parent
                    property real s: capsule.listening ? 1 + 0.5 * Math.min(1, root.level * 5) : 1
                    width: 44 * s; height: width; radius: width / 2
                    color: "transparent"; border.width: 2
                    border.color: Qt.rgba(capsule.tint.r, capsule.tint.g, capsule.tint.b, 0.4)
                    Behavior on s { NumberAnimation { duration: 90 } }
                }
                Rectangle {       // core
                    anchors.centerIn: parent
                    property real s: capsule.listening ? 1 + 0.35 * Math.min(1, root.level * 5)
                                     : (root.state_ === "thinking" || root.state_ === "working") ? 0.9 + 0.1 * Math.sin(root.phase * 2) : 1
                    width: 26 * s; height: width; radius: width / 2; color: capsule.tint
                    Behavior on s { NumberAnimation { duration: 90 } }
                    Text {
                        anchors.centerIn: parent
                        text: ({ done: "✓", error: "✕", paused: "!" })[root.state_] || ""
                        color: "#0e1016"; font.pixelSize: 17; font.bold: true; font.family: "Segoe UI"
                    }
                }
                Shape {           // spinner
                    anchors.fill: parent
                    opacity: (root.state_ === "thinking" || root.state_ === "working") ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 200 } }
                    RotationAnimation on rotation { from: 0; to: 360; duration: 1100; loops: Animation.Infinite
                                                    running: capsule.visible }
                    ShapePath {
                        strokeColor: capsule.tint; strokeWidth: 3; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                        PathAngleArc { centerX: 22; centerY: 22; radiusX: 21; radiusY: 21; startAngle: 0; sweepAngle: 100 }
                    }
                }
            }

            // spectrum
            Row {
                id: bars
                x: 84; anchors.verticalCenter: parent.verticalCenter
                spacing: 4.9
                opacity: capsule.listening ? 1 : 0
                visible: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: 200 } }
                Repeater {
                    model: 40
                    Item {
                        width: 6; height: 60
                        Rectangle {
                            anchors.centerIn: parent
                            width: 6; radius: 3
                            property real v: Math.max(root.spec[index] || 0, 0.07 + 0.045 * Math.sin(root.phase * 2 + index * 0.45))
                            height: 6 + 52 * v
                            Behavior on height { NumberAnimation { duration: 80; easing.type: Easing.OutQuad } }
                            gradient: Gradient {
                                GradientStop { position: 0; color: Qt.hsla((0.47 + index / 40 * 0.46) % 1, 0.85, 0.72, 1) }
                                GradientStop { position: 1; color: Qt.hsla((0.47 + index / 40 * 0.46) % 1, 0.80, 0.56, 1) }
                            }
                        }
                    }
                }
            }
            Column {
                anchors.right: parent.right; anchors.rightMargin: 26; anchors.verticalCenter: parent.verticalCenter
                opacity: bars.opacity; visible: bars.visible
                spacing: 1
                Text {
                    id: capTimer
                    property int secs: 0
                    anchors.right: parent.right
                    text: Math.floor(secs / 60) + ":" + ("0" + secs % 60).slice(-2)
                    color: "#eef0f5"; font.family: "Consolas"; font.pixelSize: 17; font.bold: true
                    Timer { interval: 1000; repeat: true; running: capsule.listening; onTriggered: capTimer.secs += 1 }
                    Connections { target: capsule; function onListeningChanged() { if (capsule.listening) capTimer.secs = 0 } }
                }
                Text { anchors.right: parent.right; text: root.liveOn ? root.tr("说完停一下", "pause when done") : root.tr("松开结束", "let go to finish"); color: "#8f98ad"
                       font.family: root.cn; font.pixelSize: 11 }
            }

            // word + detail
            Row {
                x: 78; anchors.verticalCenter: parent.verticalCenter; spacing: 14
                opacity: capsule.listening ? 0 : 1
                visible: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: 200 } }
                Text { id: wordText; text: root.word(root.state_); color: capsule.tint
                       font.family: root.cn; font.pixelSize: 16; font.bold: true }
                Rectangle { width: 1; height: 18; color: "#2f3650"; anchors.verticalCenter: parent.verticalCenter
                            visible: detail.text !== "" }
                Text { id: detail; text: root.statusText; color: "#eef0f5"; font.family: root.cn; font.pixelSize: 16
                       elide: Text.ElideRight; width: Math.min(implicitWidth, root.width - 300 - 160) }
            }
        }
    }

    // ------------------------------------------------------------ record panel
    // Its own small window, not part of the click-through layer: it can be dragged and folded.
    property Window panelWin: Window {
        id: panelWin
        objectName: "panelWin"
        flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
        color: "transparent"
        width: panel.width; height: Math.max(1, Math.ceil(panel.height))
        x: Screen.virtualX + Screen.width - width - 18       // until the person drags it somewhere
        y: Screen.virtualY + 96
        visible: panel.opacity > 0.005

    Rectangle {
        id: panel
        property bool shown: false
        property bool collapsed: false
        property bool hearing: false
        property bool ended: false
        property string mode: ""
        property int hidden: 0
        property real t0: 0
        property real t1: 0
        property real now: 0
        width: 470; radius: 20
        height: collapsed ? 62 : Math.min(content.implicitHeight + 26, Screen.height - 300)
        opacity: shown ? 1 : 0
        visible: opacity > 0.005
        clip: true
        gradient: Gradient {
            GradientStop { position: 0; color: "#f3191c29" }
            GradientStop { position: 1; color: "#f30c0e14" }
        }
        border.width: 1; border.color: "#33a0b4ff"
        Behavior on opacity { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }

        MouseArea {     // hold anywhere on the panel and move it; double-click folds it
            anchors.fill: parent
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property real gx: 0
            property real gy: 0
            onPressed: (m) => { var g = mapToGlobal(m.x, m.y); gx = g.x - panelWin.x; gy = g.y - panelWin.y }
            onPositionChanged: (m) => {
                if (!pressed) return
                var g = mapToGlobal(m.x, m.y)
                panelWin.x = Math.max(Screen.virtualX - panel.width + 80, Math.min(Screen.virtualX + Screen.width - 80, g.x - gx))
                panelWin.y = Math.max(Screen.virtualY + 26, Math.min(Screen.virtualY + Screen.height - 60, g.y - gy))
            }
            onDoubleClicked: panel.collapsed = !panel.collapsed
        }
        Behavior on height { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

        Timer { id: panelHide; onTriggered: panel.shown = false }
        Timer { interval: 100; repeat: true; running: panel.shown && !panel.ended; onTriggered: panel.now = Date.now() }
        ListModel { id: entries }

        function feed(kind, text) {
            var fresh = kind === "hear" || (kind === "you" && !hearing)
            if (kind === "cancel") { shown = false; glow.mode = "off"; return }
            if (fresh || ended) { entries.clear(); ended = false; mode = ""; hidden = 0; t0 = Date.now(); now = t0 }
            if (kind === "hear") { hearing = true; glow.mode = "hear" }
            else if (kind === "you") {
                hearing = false
                var m = text.match(/^\[([^\]]*)\]\s*(.*)$/)
                if (m) { mode = m[1]; text = m[2] }
                entries.append({ kind: "you", a: text, b: "", bad: false, warn: false })
                t0 = Date.now(); now = t0; glow.mode = "work"
            } else if (kind === "step") {
                var i = text.indexOf(" -> ")
                var cmd = i < 0 ? text : text.slice(0, i), out = i < 0 ? "" : text.slice(i + 4)
                entries.append({ kind: "step", a: cmd, b: out, bad: root.isBad(out), warn: out.indexOf("dry run") >= 0 })
                var n = 0
                for (var k = 0; k < entries.count; k++) if (entries.get(k).kind === "step") n++
                if (n > 9) for (k = 0; k < entries.count; k++) if (entries.get(k).kind === "step") { entries.remove(k); hidden++; break }
                glow.mode = "work"
            } else if (kind === "say") {
                entries.append({ kind: "say", a: text, b: "", bad: false, warn: false }); glow.mode = "work"
            } else if (kind === "result") {
                hearing = false; ended = true; t1 = Date.now()
                var ok = text.indexOf("ok") === 0
                var j = text.indexOf(": ")
                entries.append({ kind: "result", a: j < 0 ? "" : text.slice(j + 2), b: "", bad: !ok, warn: false })
                glow.mode = ok ? "good" : "bad"; glowOff.restart()
            }
            shown = true
            panelHide.interval = kind === "result" ? root.panelSeconds * 1000 : 240000
            panelHide.restart()
        }

        // moving accent strip: inset, so it stays inside the rounded corners
        Item {
            x: panel.radius; width: parent.width - 2 * panel.radius; height: 3; clip: true
            Rectangle {
                width: parent.width * 2; height: 3
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.00; color: "#39d0b8" } GradientStop { position: 0.125; color: "#7aa2ff" }
                    GradientStop { position: 0.25; color: "#b37feb" } GradientStop { position: 0.375; color: "#ff7ab6" }
                    GradientStop { position: 0.50; color: "#39d0b8" } GradientStop { position: 0.625; color: "#7aa2ff" }
                    GradientStop { position: 0.75; color: "#b37feb" } GradientStop { position: 0.875; color: "#ff7ab6" }
                    GradientStop { position: 1.00; color: "#39d0b8" }
                }
                NumberAnimation on x { from: -panel.width; to: 0; duration: 3200; loops: Animation.Infinite
                                       running: panel.shown && !panel.ended }
            }
        }

        Column {
            id: content
            x: 0; y: 14; width: parent.width
            spacing: 0

            Item {      // header
                width: parent.width; height: 34
                Rectangle {
                    x: 20; width: 12; height: 12; radius: 6; anchors.verticalCenter: parent.verticalCenter
                    color: panel.hearing ? "#ff5c7a" : (panel.ended ? "#5b6480" : "#39d0b8")
                    Behavior on color { ColorAnimation { duration: 250 } }
                    SequentialAnimation on opacity {
                        running: panel.shown && !panel.ended; loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 520; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1; duration: 520; easing.type: Easing.InOutSine }
                    }
                }
                Text { x: 42; anchors.verticalCenter: parent.verticalCenter; text: "U P D R A F T"; color: "#aab2c5"
                       font.family: "Segoe UI"; font.pixelSize: 12; font.bold: true }
                Rectangle {
                    x: 150; anchors.verticalCenter: parent.verticalCenter
                    visible: panel.mode !== ""
                    property color c: ({ "drive": "#39d0b8", "dry-run": "#9aa3b5", "guide": "#b37feb" })[panel.mode] || "#9aa3b5"
                    width: modeText.implicitWidth + 16; height: 20; radius: 6; color: "transparent"; border.color: c
                    Text { id: modeText; anchors.centerIn: parent; text: panel.mode.toUpperCase(); color: parent.c
                           font.family: "Segoe UI"; font.pixelSize: 11; font.bold: true }
                }
                Item {      // fold / unfold
                    anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                    width: 28; height: 24
                    Rectangle { anchors.fill: parent; radius: 7; color: foldArea.containsMouse ? "#2a2e3a" : "transparent" }
                    Text { anchors.centerIn: parent; text: panel.collapsed ? "▸" : "▾"; color: "#aab2c5"; font.pixelSize: 15 }
                    MouseArea { id: foldArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: panel.collapsed = !panel.collapsed }
                }
                Text {
                    anchors.right: parent.right; anchors.rightMargin: 50; anchors.verticalCenter: parent.verticalCenter
                    text: panel.t0 ? (Math.max(0, ((panel.ended ? panel.t1 : panel.now) - panel.t0) / 1000)).toFixed(1) + "s" : ""
                    color: "#7d8597"; font.family: "Consolas"; font.pixelSize: 13
                }
            }
            Rectangle { x: 20; width: parent.width - 40; height: 1; color: "#2a2e3a" }
            Item { width: 1; height: 12 }

            Item {      // listening row
                width: parent.width; height: panel.hearing ? 34 : 0; clip: true
                Behavior on height { NumberAnimation { duration: 200 } }
                Rectangle { x: 25; y: 9; width: 10; height: 10; radius: 5; color: "#ff5c7a" }
                Text { x: 52; y: 4; text: root.liveOn ? root.tr("正在听…  说完停一下就行", "Listening…  just pause when you are done")
                                         : root.tr("正在听…  松开按键结束", "Listening…  let go of the key to finish")
                       color: "#eef0f5"; font.family: root.cn; font.pixelSize: 15 }
            }
            Text { x: 52; visible: panel.hidden > 0; height: visible ? implicitHeight + 8 : 0
                   text: root.tr("… 前面还有 " + panel.hidden + " 步", "… " + panel.hidden + " earlier steps")
                   color: "#7d8597"; font.family: root.cn; font.pixelSize: 12 }

            Repeater {
                model: entries
                Item {
                    id: row
                    width: content.width
                    height: inner.implicitHeight + (kind === "step" ? 8 : 12)
                    property color node: kind === "you" ? "#7aa2ff" : kind === "say" ? "#ffd666"
                                         : kind === "result" ? (bad ? "#ff5c5c" : "#52c41a")
                                         : bad ? "#ff5c5c" : warn ? "#ffb000" : "#39d0b8"
                    opacity: 0
                    property real slide: 26
                    Component.onCompleted: appear.start()
                    ParallelAnimation {
                        id: appear
                        NumberAnimation { target: row; property: "opacity"; to: 1; duration: 260; easing.type: Easing.OutCubic }
                        NumberAnimation { target: row; property: "slide"; to: 0; duration: 340; easing.type: Easing.OutCubic }
                    }
                    Rectangle { x: 29.5; y: index === 0 ? 10 : 0; width: 1; height: parent.height; color: "#2a2e3a"
                                visible: !(kind === "result") || index > 0
                                Component.onCompleted: if (kind === "result") height = 10 }
                    Rectangle { property real r: kind === "step" ? 3.5 : 5.5
                                x: 30 - r; y: 9 - r; width: r * 2; height: r * 2; radius: r; color: row.node }
                    Column {
                        id: inner
                        x: 52 + row.slide; width: row.width - 52 - 24
                        spacing: 2
                        Text {
                            width: parent.width; wrapMode: Text.Wrap
                            text: kind === "result" ? ((bad ? root.tr("✕ 未完成", "✕ Not finished") : root.tr("✓ 完成", "✓ Done"))
                                                       + "  ·  " + ((panel.t1 - panel.t0) / 1000).toFixed(1) + " " + root.tr("秒", "s"))
                                                    : a
                            color: kind === "you" ? "#eef0f5" : kind === "say" ? "#ffe9a8" : kind === "result" ? row.node : "#cfd6e4"
                            font.family: kind === "step" ? "Consolas" : root.cn
                            font.pixelSize: kind === "you" ? 16 : kind === "say" ? 15 : kind === "step" ? 13 : 14
                            font.bold: kind === "you" || kind === "result"
                        }
                        Text {
                            width: parent.width; wrapMode: Text.Wrap
                            visible: text !== ""
                            text: kind === "step" && b !== "" ? ((bad ? "✕ " : warn ? "○ " : "✓ ") + b)
                                  : (kind === "result" && bad ? a : "")
                            color: kind === "step" ? (bad ? "#ff5c5c" : warn ? "#ffb000" : "#7d8597") : "#7d8597"
                            font.family: root.cn; font.pixelSize: 12
                        }
                    }
                }
            }

            Item {      // thinking row
                width: parent.width
                height: (!panel.ended && !panel.hearing && entries.count > 0) ? 28 : 0
                clip: true
                Behavior on height { NumberAnimation { duration: 200 } }
                Rectangle { x: 26.5; y: 5; width: 7; height: 7; radius: 3.5; color: "transparent"; border.color: "#7aa2ff" }
                Row {
                    x: 52; y: 0; spacing: 6
                    Text { text: root.tr("思考中", "Thinking"); color: "#7d8597"; font.family: root.cn; font.pixelSize: 13 }
                    Repeater {
                        model: 3
                        Rectangle {
                            width: 6; height: 6; radius: 3; color: "#7aa2ff"; anchors.verticalCenter: parent.verticalCenter
                            opacity: 0.25 + 0.75 * Math.max(0, Math.sin(root.phase * 2 - index * 0.9))
                        }
                    }
                }
            }
        }
    }
    }
}
