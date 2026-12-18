// The history window: every session, request, action and result. Loaded by updraft/fx.py.
import QtQuick
import QtQuick.Window

Window {
    id: win
    width: 1240; height: 800; minimumWidth: 940; minimumHeight: 600
    x: Screen.virtualX + (Screen.width - width) / 2
    y: Screen.virtualY + (Screen.height - height) / 2
    color: "#0e1016"
    title: tr("Updraft 历史记录", "Updraft history")

    readonly property string cn: "Microsoft YaHei UI"
    readonly property string lang: bridge.lang
    function tr(zh, en) { return lang === "zh" ? zh : en }

    property var db: ({ rows: [], sessions: 0, requests: 0, ok: 0, steps: 0, seconds: 0 })
    property var shown: []
    property string selKey: ""
    property var sel: null
    property bool asking: false           // the "clear everything?" question is up
    property int generation: 0            // changes when the list is rebuilt, to replay the entrance

    function reload() {
        try { db = JSON.parse(bridge.historyData()) } catch (e) { db = { rows: [], sessions: 0, requests: 0, ok: 0, steps: 0, seconds: 0 } }
        apply()
    }
    function apply() {
        var q = search.text.trim().toLowerCase(), out = []
        for (var i = 0; i < db.rows.length; i++) {
            var r = db.rows[i]
            if (!q || (r.request + " " + r.summary + " " + r.said.join(" ") + " " + r.blob).toLowerCase().indexOf(q) >= 0) out.push(r)
        }
        // the session header belongs to the first row of each session that is still shown
        var last = null
        for (i = 0; i < out.length; i++) { out[i].head = out[i].sid !== last; last = out[i].sid }
        generation++
        shown = out
        var keep = null
        for (i = 0; i < out.length; i++) if (out[i].key === selKey) keep = out[i]
        pick(keep || (out.length ? out[0] : null), false)
    }
    function pick(r, show) {
        sel = r; selKey = r ? r.key : ""
        detailIn.restart()
        if (show && r) for (var i = 0; i < shown.length; i++) if (shown[i].key === r.key) list.positionViewAtIndex(i, ListView.Contain)
    }
    function step(d) {
        if (!shown.length) return
        var at = 0
        for (var i = 0; i < shown.length; i++) if (shown[i].key === selKey) at = i
        pick(shown[Math.max(0, Math.min(shown.length - 1, at + d))], true)
    }
    function took(s) { return s < 120 ? Math.round(s) + " " + tr("秒", "s") : (s / 60).toFixed(1) + " " + tr("分钟", "min") }

    onVisibleChanged: if (visible) { reload(); intro.restart() }
    Connections {
        target: bridge
        function onShowHistory() { win.show(); win.raise(); bridge.toFront(win, true); win.reload(); intro.restart() }
        function onHistoryChanged() { if (win.visible) win.reload() }
    }
    Shortcut { sequence: "Esc"; onActivated: win.asking ? win.asking = false : win.close() }
    Shortcut { sequence: "F5"; onActivated: win.reload() }
    Shortcut { sequence: "Up"; onActivated: win.step(-1) }
    Shortcut { sequence: "Down"; onActivated: win.step(1) }

    property real introT: 1
    NumberAnimation { id: intro; target: win; property: "introT"; from: 0; to: 1; duration: 520; easing.type: Easing.OutCubic }

    component Pill: Rectangle {
        id: pill
        property string label: ""
        property color ink: "#eef0f5"
        signal clicked()
        width: pillText.implicitWidth + 34; height: 34; radius: 10
        color: pa.pressed ? "#2b3144" : pa.containsMouse ? "#232838" : "#191d2a"
        border.width: 1; border.color: pa.containsMouse ? Qt.rgba(ink.r, ink.g, ink.b, 0.55) : "#2c3246"
        scale: pa.pressed ? 0.96 : 1
        Behavior on color { ColorAnimation { duration: 130 } }
        Behavior on border.color { ColorAnimation { duration: 130 } }
        Behavior on scale { NumberAnimation { duration: 100 } }
        Text { id: pillText; anchors.centerIn: parent; text: pill.label; color: pill.ink; font.family: win.cn; font.pixelSize: 14 }
        MouseArea { id: pa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pill.clicked() }
    }
    component Chip: Rectangle {
        property string label: ""
        property color ink: "#9aa3b5"
        width: chipText.implicitWidth + 22; height: 28; radius: 8
        color: Qt.rgba(ink.r, ink.g, ink.b, 0.10); border.width: 1; border.color: Qt.rgba(ink.r, ink.g, ink.b, 0.45)
        Text { id: chipText; anchors.centerIn: parent; text: parent.label; color: parent.ink; font.family: win.cn; font.pixelSize: 13; font.bold: true }
    }
    component Thumb: Rectangle {       // a thin scroll indicator for a Flickable
        property Flickable view
        anchors.right: view.right; anchors.rightMargin: 3
        y: view.y + view.visibleArea.yPosition * view.height
        width: 5; radius: 2.5; height: Math.max(30, view.visibleArea.heightRatio * view.height)
        color: "#5b6480"
        opacity: view.visibleArea.heightRatio < 1 ? (view.moving ? 0.9 : 0.35) : 0
        Behavior on opacity { NumberAnimation { duration: 250 } }
    }

    // ------------------------------------------------------------ header
    Rectangle {
        id: head
        width: parent.width; height: 196
        gradient: Gradient { GradientStop { position: 0; color: "#161b2b" } GradientStop { position: 1; color: "#0e1016" } }
        Rectangle {     // soft colour wash, drifting
            width: 620; height: 300; radius: 150; y: -170; opacity: 0.20; color: "#39d0b8"
            SequentialAnimation on x { loops: Animation.Infinite; running: win.visible
                NumberAnimation { from: 120; to: 520; duration: 9000; easing.type: Easing.InOutSine }
                NumberAnimation { from: 520; to: 120; duration: 9000; easing.type: Easing.InOutSine } }
        }
        Rectangle { width: 520; height: 260; radius: 130; x: parent.width - 560; y: -170; opacity: 0.16; color: "#7aa2ff" }
        Item {          // accent strip
            width: parent.width; height: 3; clip: true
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
                NumberAnimation on x { from: -head.width; to: 0; duration: 6000; loops: Animation.Infinite; running: win.visible }
            }
        }
        Row {
            x: 28; y: 26; spacing: 14
            Text { text: win.tr("历史记录", "History"); color: "#eef0f5"; font.family: win.cn; font.pixelSize: 27; font.bold: true }
            Text { text: "U P D R A F T"; color: "#7d8597"; font.family: "Segoe UI"; font.pixelSize: 12; font.bold: true
                   anchors.baseline: parent.children[0].baseline }
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 28; y: 24; spacing: 10
            Rectangle {
                width: 300; height: 34; radius: 10; color: "#151927"
                border.width: 1; border.color: search.activeFocus ? "#7aa2ff" : "#2c3246"
                Behavior on border.color { ColorAnimation { duration: 150 } }
                Text { x: 14; anchors.verticalCenter: parent.verticalCenter; text: win.tr("搜索", "Search"); color: "#5f6880"
                       font.family: win.cn; font.pixelSize: 14; visible: search.text === "" && !search.inputMethodComposing }
                TextInput { id: search; anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; clip: true
                            verticalAlignment: TextInput.AlignVCenter; color: "#eef0f5"; selectionColor: "#3d5aa8"; selectByMouse: true
                            font.family: win.cn; font.pixelSize: 14; onTextChanged: win.apply() }
            }
            Pill { label: win.tr("刷新", "Refresh"); onClicked: win.reload() }
            Pill { label: win.tr("清空历史", "Clear history"); ink: "#ff9c9c"; onClicked: win.asking = true }
        }
        Row {           // stat cards
            x: 28; y: 86; spacing: 14
            Repeater {
                model: [
                    { label: win.tr("会话", "Sessions"), value: win.db.sessions, text: "", ink: "#7aa2ff" },
                    { label: win.tr("请求", "Requests"), value: win.db.requests, text: "", ink: "#eef0f5" },
                    { label: win.tr("成功率", "Success"), value: win.db.requests ? Math.round(100 * win.db.ok / win.db.requests) : -1,
                      text: "%", ink: win.db.requests && win.db.ok === win.db.requests ? "#52c41a" : "#ffd666" },
                    { label: win.tr("操作步数", "Actions"), value: win.db.steps, text: "", ink: "#39d0b8" },
                    { label: win.tr("总用时", "Total time"), value: -2, text: win.took(win.db.seconds), ink: "#b37feb" } ]
                Rectangle {
                    id: stat
                    required property var modelData
                    required property int index
                    property real t: Math.max(0, Math.min(1, win.introT * 1.6 - index * 0.12))
                    property real n: modelData.value
                    Behavior on n { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
                    width: 176; height: 86; radius: 14; color: sa.containsMouse ? "#1d2232" : "#171b28"
                    border.width: 1; border.color: sa.containsMouse ? Qt.rgba(ink.r, ink.g, ink.b, 0.5) : "#262c3e"
                    property color ink: modelData.ink
                    opacity: t; transform: Translate { y: 14 * (1 - stat.t) }
                    Behavior on color { ColorAnimation { duration: 150 } }
                    Behavior on border.color { ColorAnimation { duration: 150 } }
                    Rectangle { x: 16; y: 17; width: 3; height: 14; radius: 1.5; color: stat.ink }
                    Text { x: 28; y: 14; text: stat.modelData.label; color: "#9aa3b5"; font.family: win.cn; font.pixelSize: 13 }
                    Text { x: 16; y: 40; color: stat.ink; font.family: "Segoe UI"; font.pixelSize: 26; font.bold: true
                           text: stat.modelData.value === -2 ? stat.modelData.text
                                 : stat.modelData.value === -1 ? "–" : Math.round(stat.n * Math.min(1, win.introT * 1.3)) + stat.modelData.text }
                    MouseArea { id: sa; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
                }
            }
        }
        Text { anchors.right: parent.right; anchors.rightMargin: 28; y: 150; visible: search.text.trim() !== ""
               text: win.tr("已筛选：" + win.shown.length + " / " + win.db.rows.length + " 条", "Filtered: " + win.shown.length + " of " + win.db.rows.length)
               color: "#ffd666"; font.family: win.cn; font.pixelSize: 13 }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: "#222737" }
    }

    // ------------------------------------------------------------ list of requests
    Rectangle { id: side; y: head.height; width: 470; height: parent.height - head.height; color: "#11141d" }
    Rectangle { x: side.width; y: head.height; width: 1; height: side.height; color: "#222737" }
    Text { visible: win.shown.length === 0; anchors.horizontalCenter: side.horizontalCenter; y: head.height + 90
           text: search.text.trim() === "" ? win.tr("没有记录", "No history yet") : win.tr("没有匹配的记录", "Nothing matches")
           color: "#7d8597"; font.family: win.cn; font.pixelSize: 15 }
    ListView {
        id: list
        x: 0; y: head.height + 6; width: side.width; height: side.height - 12
        clip: true; model: win.shown; boundsBehavior: Flickable.StopAtBounds
        cacheBuffer: 600
        delegate: Item {
            id: row
            required property var modelData
            required property int index
            property bool chosen: modelData.key === win.selKey
            width: list.width; height: (modelData.head ? 40 : 0) + 76
            property real t: 0
            Component.onCompleted: { enter.gen = win.generation; enter.start() }
            SequentialAnimation {
                id: enter
                property int gen: 0
                PauseAnimation { duration: Math.min(row.index, 14) * 28 }
                NumberAnimation { target: row; property: "t"; to: 1; duration: 300; easing.type: Easing.OutCubic }
            }
            opacity: t; transform: Translate { x: -18 * (1 - row.t) }
            Item {
                visible: row.modelData.head; width: parent.width; height: 40
                Text { x: 24; y: 16; text: win.tr("会话", "Session") + "  " + row.modelData.when; color: "#9aa3b5"
                       font.family: win.cn; font.pixelSize: 12; font.bold: true }
                Text { anchors.right: parent.right; anchors.rightMargin: 24; y: 16
                       text: win.tr(row.modelData.count + " 条", row.modelData.count + " requests"); color: "#7d8597"
                       font.family: win.cn; font.pixelSize: 12 }
            }
            Rectangle {
                id: cardBg
                x: 14; y: (row.modelData.head ? 40 : 0) + 4; width: parent.width - 28; height: 68; radius: 12
                color: row.chosen ? "#232a40" : ra.containsMouse ? "#1b2030" : "#161a26"
                border.width: 1; border.color: row.chosen ? "#5570c8" : ra.containsMouse ? "#333b55" : "#202536"
                scale: ra.pressed ? 0.985 : 1
                Behavior on color { ColorAnimation { duration: 140 } }
                Behavior on border.color { ColorAnimation { duration: 140 } }
                Behavior on scale { NumberAnimation { duration: 100 } }
                Rectangle { x: 0; anchors.verticalCenter: parent.verticalCenter; width: 3; radius: 1.5; color: "#7aa2ff"
                            height: row.chosen ? 36 : 0; Behavior on height { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } } }
                Rectangle { x: 16; y: 16; width: 10; height: 10; radius: 5; color: row.modelData.ok ? "#52c41a" : "#ff5c5c" }
                Text { x: 36; y: 10; width: parent.width - 52; text: row.modelData.request; elide: Text.ElideRight; color: "#eef0f5"
                       font.family: win.cn; font.pixelSize: 15; font.bold: true }
                Text { x: 36; y: 40; text: row.modelData.clock; color: "#7d8597"; font.family: "Consolas"; font.pixelSize: 12 }
                Text { x: 104; y: 40; text: row.modelData.mode.toUpperCase(); font.family: "Segoe UI"; font.pixelSize: 11; font.bold: true
                       color: ({ "drive": "#39d0b8", "dry-run": "#9aa3b5", "guide": "#b37feb" })[row.modelData.mode] || "#9aa3b5" }
                Text { anchors.right: parent.right; anchors.rightMargin: 16; y: 40; color: "#7d8597"; font.family: win.cn; font.pixelSize: 12
                       text: win.tr(row.modelData.steps.length + " 步  ·  " + row.modelData.seconds + " 秒",
                                    row.modelData.steps.length + " steps  ·  " + row.modelData.seconds + " s") }
                MouseArea { id: ra; anchors.fill: parent; hoverEnabled: true; onClicked: win.pick(row.modelData, false) }
            }
        }
    }
    Thumb { view: list }

    // ------------------------------------------------------------ one request in full
    Flickable {
        id: detail
        x: side.width + 1; y: head.height; width: parent.width - x; height: parent.height - y
        clip: true; contentHeight: body.height + 60; boundsBehavior: Flickable.StopAtBounds
        property real t: 1
        NumberAnimation { id: detailIn; target: detail; property: "t"; from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic
                          onStarted: detail.contentY = 0 }
        Text { visible: !win.sel; x: 40; y: 60; width: parent.width - 80; wrapMode: Text.Wrap; color: "#7d8597"
               text: win.tr("直接说话（Live），或按住说话键、按 F9 输入，记录会出现在这里。", "Just talk (Live), hold the talk key, or press F9 to type. Your requests will show up here.")
               font.family: win.cn; font.pixelSize: 15 }
        Column {
            id: body
            visible: !!win.sel
            x: 40; y: 30 + 12 * (1 - detail.t); width: detail.width - 80; spacing: 0
            opacity: detail.t
            Row {
                spacing: 8
                Chip { label: win.sel && win.sel.ok ? win.tr("✓ 完成", "✓ Done") : win.tr("✕ 未完成", "✕ Not finished")
                       ink: win.sel && win.sel.ok ? "#52c41a" : "#ff5c5c" }
                Chip { label: win.sel ? win.sel.mode.toUpperCase() : ""; visible: label !== ""
                       ink: win.sel ? (({ "drive": "#39d0b8", "dry-run": "#9aa3b5", "guide": "#b37feb" })[win.sel.mode] || "#9aa3b5") : "#9aa3b5" }
                Chip { label: win.sel ? win.sel.stamp : "" }
                Chip { label: win.sel ? win.sel.seconds + " " + win.tr("秒", "s") : "" }
            }
            Item { width: 1; height: 18 }
            Text { width: parent.width; text: win.sel ? win.sel.request : ""; wrapMode: Text.Wrap; color: "#eef0f5"
                   font.family: win.cn; font.pixelSize: 22; font.bold: true; lineHeight: 1.2 }
            Item { width: 1; height: 22 }
            Text { visible: !!win.sel && win.sel.steps.length > 0; height: visible ? implicitHeight + 12 : 0
                   text: win.sel ? win.tr("操作  ·  " + win.sel.steps.length + " 步", "Actions  ·  " + win.sel.steps.length) : ""
                   color: "#9aa3b5"; font.family: win.cn; font.pixelSize: 12; font.bold: true }
            Repeater {
                model: win.sel ? win.sel.steps : []
                Item {
                    id: st
                    required property var modelData
                    required property int index
                    property color ink: modelData.bad ? "#ff5c5c" : modelData.warn ? "#ffb000" : "#39d0b8"
                    width: body.width; height: stCard.height + 8
                    Rectangle { x: 6.5; width: 1; height: parent.height; color: "#2a2e3a" }
                    Rectangle { x: 3; y: 16; width: 8; height: 8; radius: 4; color: st.ink }
                    Rectangle {
                        id: stCard
                        x: 30; width: parent.width - 30; height: stCol.height + 20; radius: 10; color: "#151925"
                        border.width: 1; border.color: "#212638"
                        Column {
                            id: stCol; x: 14; y: 10; width: parent.width - 28; spacing: 4
                            Text { width: parent.width; text: st.modelData.cmd; wrapMode: Text.WrapAnywhere; color: "#dbe1ee"
                                   font.family: "Consolas"; font.pixelSize: 14 }
                            Text { width: parent.width; visible: st.modelData.out !== ""; wrapMode: Text.Wrap
                                   text: (st.modelData.bad ? "✕ " : st.modelData.warn ? "○ " : "✓ ") + st.modelData.out
                                   color: st.modelData.bad ? "#ff8a8a" : st.modelData.warn ? "#ffc552" : "#7d8597"
                                   font.family: win.cn; font.pixelSize: 13 }
                        }
                    }
                }
            }
            Repeater {
                model: win.sel ? win.sel.said : []
                Item {
                    required property var modelData
                    width: body.width; height: sayT.height + 26
                    Rectangle { x: 6.5; width: 1; height: parent.height; color: "#2a2e3a" }
                    Rectangle { x: 1.5; y: 13; width: 11; height: 11; radius: 5.5; color: "#ffd666" }
                    Text { id: sayT; x: 30; y: 8; width: parent.width - 30; text: parent.modelData; wrapMode: Text.Wrap; color: "#ffe9a8"
                           font.family: win.cn; font.pixelSize: 16; lineHeight: 1.25 }
                }
            }
            Item {
                width: body.width; height: endCol.height + 20
                property color ink: win.sel && win.sel.ok ? "#52c41a" : "#ff5c5c"
                Rectangle { x: 6.5; width: 1; height: 18; color: "#2a2e3a" }
                Rectangle { x: 1; y: 12; width: 12; height: 12; radius: 6; color: parent.ink }
                Column {
                    id: endCol; x: 30; y: 6; width: parent.width - 30; spacing: 4
                    Text { text: win.sel && win.sel.ok ? win.tr("完成", "Done") : win.tr("未完成", "Not finished"); color: parent.parent.ink
                           font.family: win.cn; font.pixelSize: 16; font.bold: true }
                    Text { width: parent.width; text: win.sel ? win.sel.summary : ""; wrapMode: Text.Wrap; color: "#b9c1d2"
                           font.family: win.cn; font.pixelSize: 14; lineHeight: 1.25 }
                }
            }
        }
    }
    Thumb { view: detail }

    // ------------------------------------------------------------ clear everything?
    Rectangle {
        anchors.fill: parent; color: "#b0080a10"
        opacity: win.asking ? 1 : 0; visible: opacity > 0.01
        Behavior on opacity { NumberAnimation { duration: 180 } }
        MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: win.asking = false; onWheel: function(w) {} }
        Rectangle {
            anchors.centerIn: parent; width: 460; height: 190; radius: 18; color: "#181c29"; border.width: 1; border.color: "#5a3340"
            scale: win.asking ? 1 : 0.92
            Behavior on scale { NumberAnimation { duration: 240; easing.type: Easing.OutBack } }
            MouseArea { anchors.fill: parent }
            Text { x: 28; y: 26; text: win.tr("清空历史", "Clear history"); color: "#ff9c9c"; font.family: win.cn; font.pixelSize: 18; font.bold: true }
            Text { x: 28; y: 64; width: parent.width - 56; wrapMode: Text.Wrap; color: "#dfe4ee"; lineHeight: 1.25
                   text: win.tr("删除本机保存的全部历史记录？此操作无法撤销。", "Delete all history saved on this PC? This cannot be undone.")
                   font.family: win.cn; font.pixelSize: 15 }
            Row {
                anchors.right: parent.right; anchors.rightMargin: 28; anchors.bottom: parent.bottom; anchors.bottomMargin: 24; spacing: 10
                Pill { label: win.tr("取消", "Cancel"); onClicked: win.asking = false }
                Pill { label: win.tr("全部删除", "Delete all"); ink: "#ff9c9c"
                       onClicked: { bridge.clearHistory(); win.asking = false; win.reload() } }
            }
        }
    }
}
