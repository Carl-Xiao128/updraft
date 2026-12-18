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

    // ------------------------------------------------------------ first-run setup
    // Which Live service, its key, the permissions. What it shows comes from updraft/setup.py;
    // a key typed here is handed to the app and the field is emptied at once.
    property Window setupWin: Window {
        id: sw
        property var st: ({ service: "openai", keys: ({}), permissions: [], planner: "", planner_spec: "auto", planners: [],
                            live_model: "", can_restart: false })
        property string note: ""
        property bool noteBad: false
        property bool busy: false
        property bool advanced: false
        readonly property bool hasKey: !!(st.keys && st.keys[st.service])
        readonly property bool permsOk: {
            var list = st.permissions || []
            for (var i = 0; i < list.length; i++) if (!list[i].ok) return false
            return true
        }
        function tr(zh, en) { return bridge.lang === "zh" ? zh : en }
        function tell(what, more) {
            var m = more || {}
            m.what = what
            bridge.setupSend(JSON.stringify(m))
        }
        flags: Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        color: "transparent"
        width: 680; height: sCard.height + 70
        x: Screen.virtualX + (Screen.width - width) / 2
        y: Screen.virtualY + Math.max(30, (Screen.height - height) / 2 - 20)

        function take(json) {
            var m = JSON.parse(json)
            if (m.state) st = m.state
            if (m.note !== undefined) { note = m.note; noteBad = !!m.bad }
            busy = false
            if (m.close) { shut(); return }
            if (m.show && !visible) {
                swHide.stop(); note = m.note || ""; advanced = false
                modelBox.text = st.live_model || ""
                sCard.shownIn = false; visible = true; sCard.shownIn = true
                bridge.toFront(sw, false); keyBox.forceActiveFocus()
            }
        }
        function shut() { keyBox.text = ""; sCard.shownIn = false; swHide.restart() }
        function saveKey() {
            var k = keyBox.text.trim()
            if (!k || busy) return
            busy = true; note = tr("正在向服务确认这个密钥…", "Checking the key with the service…"); noteBad = false
            tell("key", { vendor: st.service, value: k })
            keyBox.text = ""
        }
        onClosing: function(close) { keyBox.text = ""; sCard.shownIn = false }
        Timer { id: swHide; interval: 230; onTriggered: sw.visible = false }
        Shortcut { sequence: "Esc"; onActivated: sw.shut() }

        // A form to read and type into: a solid plate behind the card, not the see-through one of the small dialogs.
        Rectangle { x: sCard.x; y: sCard.y; width: sCard.width; height: sCard.height; radius: 20; color: "#11131b"
                    opacity: sCard.opacity; scale: sCard.scale }
        Card {
            id: sCard
            x: 35; y: 30; width: parent.width - 70; height: innerHeight + 52
            accent: "#39d0b8"
            Column {
                id: sCol
                width: parent.width; spacing: 12
                onHeightChanged: parent.height = height

                Item {      // title; hold it to move the window
                    width: parent.width; height: 30
                    MouseArea {
                        anchors.fill: parent
                        property real gx: 0
                        property real gy: 0
                        onPressed: (m) => { var g = mapToGlobal(m.x, m.y); gx = g.x - sw.x; gy = g.y - sw.y }
                        onPositionChanged: (m) => { if (pressed) { var g = mapToGlobal(m.x, m.y); sw.x = g.x - gx; sw.y = g.y - gy } }
                    }
                    Text { text: sw.tr("设置 Updraft", "Set up Updraft"); color: "#f2f3f5"; font.family: dialogs.cn
                           font.pixelSize: 19; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                    Rectangle {
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        width: 28; height: 28; radius: 14; color: sClose.containsMouse ? "#3a4158" : "#232838"
                        Text { anchors.centerIn: parent; text: "✕"; color: "#c9d0e0"; font.pixelSize: 13 }
                        MouseArea { id: sClose; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: sw.shut() }
                    }
                }
                Text { width: parent.width; wrapMode: Text.Wrap; color: "#aab2c5"; font.family: dialogs.cn; font.pixelSize: 13
                       text: sw.tr("Live 模式会一直听你说话并操作电脑。它需要一个服务的密钥，以及系统的几项权限。",
                                   "Live listens to you and works the computer. It needs a key for one service and a few permissions from the system.") }

                // ---- 1: the service
                Text { text: sw.tr("1 · 选择服务", "1 · Choose a service"); color: "#7aa2ff"; font.family: dialogs.cn
                       font.pixelSize: 13; font.bold: true }
                Row {
                    width: parent.width; spacing: 12
                    Repeater {
                        model: [
                            { id: "openai", name: "OpenAI",
                              zh: "中英混说听得更准，能忽略不是对它说的话。按用量付费。",
                              en: "Hears mixed Chinese and English better and can ignore talk not meant for it. Paid per use." },
                            { id: "gemini", name: "Google",
                              zh: "有免费额度。无法判断你是不是在对它说话。",
                              en: "Has a free tier. Cannot tell whether you are talking to it." } ]
                        Rectangle {
                            property bool picked: sw.st.service === modelData.id
                            property bool keyed: !!(sw.st.keys && sw.st.keys[modelData.id])
                            width: (sCol.width - 12) / 2; height: 104; radius: 14
                            color: picked ? "#1d2a33" : (tile.containsMouse ? "#1c2030" : "#161a26")
                            border.width: picked ? 2 : 1; border.color: picked ? "#39d0b8" : "#30364a"
                            Text { x: 14; y: 12; text: modelData.name; color: "#f2f3f5"; font.family: dialogs.cn
                                   font.pixelSize: 16; font.bold: true }
                            Text { anchors.right: parent.right; anchors.rightMargin: 14; y: 14
                                   text: parent.keyed ? sw.tr("✓ 已有密钥", "✓ key saved") : sw.tr("还没有密钥", "no key yet")
                                   color: parent.keyed ? "#52c41a" : "#7d8597"; font.family: dialogs.cn; font.pixelSize: 12 }
                            Text { x: 14; y: 40; width: parent.width - 28; wrapMode: Text.Wrap
                                   text: sw.tr(modelData.zh, modelData.en); color: "#aab2c5"; font.family: dialogs.cn; font.pixelSize: 12 }
                            MouseArea { id: tile; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                        onClicked: { sw.note = ""; sw.tell("service", { value: modelData.id }) } }
                        }
                    }
                }
                Row {
                    width: parent.width; spacing: 10
                    Rectangle {
                        width: parent.width - saveBtn.width - 10; height: 44; radius: 12; color: "#161a26"
                        border.width: 1; border.color: keyBox.activeFocus ? "#7aa2ff" : "#30364a"
                        TextInput {
                            id: keyBox
                            anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14
                            verticalAlignment: TextInput.AlignVCenter; clip: true
                            echoMode: TextInput.Password            // a key is never shown on screen
                            color: "#f2f3f5"; selectionColor: "#3d5aa8"; selectByMouse: true
                            font.family: dialogs.cn; font.pixelSize: 15
                            Keys.onReturnPressed: sw.saveKey()
                            Keys.onEnterPressed: sw.saveKey()
                            Keys.onEscapePressed: sw.shut()
                        }
                        Text { anchors.fill: parent; anchors.leftMargin: 14; verticalAlignment: Text.AlignVCenter
                               visible: keyBox.text === ""; color: "#5b6480"; font.family: dialogs.cn; font.pixelSize: 14
                               text: sw.hasKey ? sw.tr("粘贴新密钥可替换现有的", "Paste a new key to replace the saved one")
                                               : sw.tr("把密钥粘贴到这里", "Paste the key here") }
                    }
                    Btn { id: saveBtn; label: sw.tr("保存密钥", "Save key"); opacity: sw.busy ? 0.5 : 1
                          onClicked: sw.saveKey() }
                }
                Text { width: parent.width; wrapMode: Text.Wrap; color: "#7d8597"; font.family: dialogs.cn; font.pixelSize: 12
                       text: sw.st.service === "gemini"
                             ? sw.tr("在 aistudio.google.com 的 “Get API key” 里创建。密钥保存在这台电脑的钥匙串里。",
                                     "Create one at aistudio.google.com under “Get API key”. It is kept in this computer's keychain.")
                             : sw.tr("在 platform.openai.com 的 “API keys” 里创建。密钥保存在这台电脑的钥匙串里。",
                                     "Create one at platform.openai.com under “API keys”. It is kept in this computer's keychain.") }
                Text { width: parent.width; wrapMode: Text.Wrap; visible: sw.note !== ""
                       text: sw.note; color: sw.noteBad ? "#ff5c5c" : "#52c41a"; font.family: dialogs.cn; font.pixelSize: 13 }

                // ---- 2: permissions
                Text { visible: (sw.st.permissions || []).length > 0
                       text: sw.tr("2 · 系统权限", "2 · Permissions"); color: "#7aa2ff"; font.family: dialogs.cn
                       font.pixelSize: 13; font.bold: true }
                Repeater {
                    model: sw.st.permissions || []
                    Item {
                        width: sCol.width; height: 38
                        Text { x: 2; anchors.verticalCenter: parent.verticalCenter; text: modelData.ok ? "✓" : "✕"
                               color: modelData.ok ? "#52c41a" : "#ff5c5c"; font.pixelSize: 15; font.bold: true }
                        Column {
                            x: 28; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 28 - 150
                            Text { text: modelData.name; color: "#eef0f5"; font.family: dialogs.cn; font.pixelSize: 14 }
                            Text { width: parent.width; elide: Text.ElideRight; text: modelData.what; color: "#7d8597"
                                   font.family: dialogs.cn; font.pixelSize: 11 }
                        }
                        Btn { visible: !modelData.ok; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                              height: 32; label: sw.tr("打开设置", "Open settings")
                              onClicked: sw.tell("open", { which: modelData.name }) }
                    }
                }
                Row {
                    visible: (sw.st.permissions || []).length > 0 && !sw.permsOk
                    spacing: 10
                    Btn { height: 34; label: sw.tr("重新检查", "Check again"); onClicked: sw.tell("recheck") }
                    Btn { height: 34; visible: sw.st.can_restart; label: sw.tr("重启 Updraft", "Restart Updraft")
                          onClicked: sw.tell("restart") }
                    Text { anchors.verticalCenter: parent.verticalCenter; color: "#7d8597"; font.family: dialogs.cn; font.pixelSize: 12
                           text: sw.tr("打开开关后需要重启 Updraft 才生效", "After turning one on, Updraft has to start again") }
                }

                // ---- the planner, and the model name for those who want it
                Text { width: parent.width; wrapMode: Text.Wrap; color: "#7d8597"; font.family: dialogs.cn; font.pixelSize: 12
                       text: sw.st.planner !== ""
                             ? sw.tr("较长的任务交给：", "Longer jobs go to: ") + sw.st.planner
                             : sw.tr("可选：较长的任务要有一个规划模型。Claude：安装 Claude Code 后运行 claude 并登录，不需要密钥。OpenAI：用上面的 OpenAI 密钥。",
                                     "Optional: longer jobs need a planner. Claude: install Claude Code, run `claude` and sign in; no key needed. OpenAI: uses the OpenAI key above.") }
                Row {
                    spacing: 8
                    Repeater {
                        model: sw.st.planners || []
                        Rectangle {
                            required property var modelData
                            property bool chosen: modelData.spec === sw.st.planner_spec
                            width: chip.implicitWidth + 26; height: 30; radius: 15
                            color: chosen ? "#16302c" : "#161a26"; opacity: modelData.ok ? 1 : 0.55
                            border.width: 1; border.color: chosen ? "#3fd9b6" : "#2a3042"
                            Text { id: chip; anchors.centerIn: parent; text: modelData.label + (modelData.ok ? "" : sw.tr("（未就绪）", " (not ready)"))
                                   color: chosen ? "#e8edf7" : "#aab2c5"; font.family: dialogs.cn; font.pixelSize: 12 }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                        onClicked: sw.tell("planner", { value: modelData.spec }) }
                        }
                    }
                }
                Text { text: (sw.advanced ? "▾ " : "▸ ") + sw.tr("高级", "Advanced"); color: "#8a93a8"; font.family: dialogs.cn
                       font.pixelSize: 12
                       MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: sw.advanced = !sw.advanced } }
                Row {
                    visible: sw.advanced; spacing: 10
                    Text { anchors.verticalCenter: parent.verticalCenter; text: sw.tr("Live 模型", "Live model"); color: "#aab2c5"
                           font.family: dialogs.cn; font.pixelSize: 13 }
                    Rectangle {
                        width: 300; height: 36; radius: 10; color: "#161a26"
                        border.width: 1; border.color: modelBox.activeFocus ? "#7aa2ff" : "#30364a"
                        TextInput { id: modelBox; anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                                    verticalAlignment: TextInput.AlignVCenter; clip: true; color: "#f2f3f5"; selectByMouse: true
                                    font.family: "Menlo"; font.pixelSize: 13
                                    onEditingFinished: sw.tell("model", { value: text.trim() }) }
                        Text { anchors.fill: parent; anchors.leftMargin: 12; verticalAlignment: Text.AlignVCenter
                               visible: modelBox.text === ""; color: "#5b6480"; font.family: dialogs.cn; font.pixelSize: 12
                               text: sw.tr("留空 = 该服务的默认模型", "blank = the service's default") }
                    }
                }

                Item {
                    width: parent.width; height: 44
                    Text { anchors.verticalCenter: parent.verticalCenter; visible: !sw.hasKey; color: "#7d8597"
                           font.family: dialogs.cn; font.pixelSize: 12
                           text: sw.tr("先为选中的服务保存一个密钥", "Save a key for the chosen service first") }
                    Btn { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; primary: true
                          opacity: sw.hasKey ? 1 : 0.4
                          label: sw.tr("完成并开启 Live", "Finish and turn Live on")
                          onClicked: if (sw.hasKey) { sw.tell("model", { value: modelBox.text.trim() }); sw.tell("done") } }
                }
            }
        }
    }

    property Connections link: Connections {
        target: bridge
        function onConfirm(id, q, yes, no, timeout, title, tpl) { cw.open(id, q, yes, no, timeout, title, tpl) }
        function onAsk(title, prompt, hint) { aw.open(title, prompt, hint) }
        function onSetup(json) { sw.take(json) }
    }
}
