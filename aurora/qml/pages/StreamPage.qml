import QtQuick 2.6
import Sailfish.Silica 1.0
import "../components"

Page {
    id: page
    allowedOrientations: Orientation.All

    readonly property var modeList: ["M1", "M2", "M3", "M4", "M5", "M6", "Sigma"]

    function modeDescription(m) {
        switch (m) {
        case "M1": return qsTr("JSON вместо полного JPEG")
        case "M2": return qsTr("сжатие JSON (qCompress)")
        case "M3": return qsTr("адаптивный пропуск при медленном канале")
        case "M4": return qsTr("приоритет person, conf >= 55%")
        case "M5": return qsTr("отправка при изменении сцены")
        case "M6": return qsTr("буфер и догоняющая передача")
        case "Sigma": return qsTr("M2 + M3 + M4 + M5")
        default: return ""
        }
    }

    function refreshDebug() {
        debugPanel.setLine(qsTr("Режим"), pipeline.mode)
        debugPanel.setLine(qsTr("Мост"), pipeline.cameraHost + ":" + pipeline.cameraPort)
        debugPanel.setLine(qsTr("Сервер"), String(pipeline.serverUrl))
        debugPanel.setLine(qsTr("Камера"), pipeline.cameraConnected ? qsTr("подключена") : qsTr("нет связи"))
        debugPanel.setLine(qsTr("Принято"), pipeline.framesReceived)
        debugPanel.setLine(qsTr("Отправлено"), pipeline.framesProcessed)
        debugPanel.setLine(qsTr("Пропуск"), pipeline.framesSkipped)
        debugPanel.setLine(qsTr("Буфер"), pipeline.framesBuffered)
        debugPanel.setLine(qsTr("Uplink, B"), pipeline.bytesSent)
        debugPanel.setLine(qsTr("infer, ms"), pipeline.lastInferMs.toFixed(1))
        debugPanel.setLine(qsTr("uplink, ms"), pipeline.lastUploadMs.toFixed(1))
        debugPanel.setLine(qsTr("e2e, ms"), pipeline.lastE2eMs.toFixed(1))
        debugPanel.setLine(qsTr("wire, B"), pipeline.lastWireBytes)
        debugPanel.setLine(qsTr("avg RTT, ms"), pipeline.avgUploadMs.toFixed(0))
        debugPanel.setLine(qsTr("JPEG in, B"), pipeline.lastJpegBytes)
        debugPanel.setLine(qsTr("JSON, B"), pipeline.lastJsonBytes)
    }

    Connections {
        target: pipeline
        onStatsChanged: page.refreshDebug()
        onStatusMessageChanged: page.refreshDebug()
        onCameraConnectedChanged: page.refreshDebug()
        onModeChanged: page.refreshDebug()
    }

    Component.onCompleted: refreshDebug()

    SilicaFlickable {
        anchors.fill: parent
        contentHeight: column.height

        Column {
            id: column
            width: page.width
            spacing: Theme.paddingMedium

            PageHeader {
                title: qsTr("Aurora Edge")
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.WordWrap
                color: Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                text: qsTr("Периферийная обработка и uplink")
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.WordWrap
                color: pipeline.cameraConnected ? Theme.primaryColor : Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                text: pipeline.cameraConnected
                      ? qsTr("Мост камеры: подключено")
                      : qsTr("Мост камеры: нет связи")
            }

            Label {
                x: Theme.horizontalPageMargin
                color: pipeline.running ? Theme.highlightColor : Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                text: pipeline.running ? qsTr("Поток: активен") : qsTr("Поток: остановлен")
            }

            ComboBox {
                id: modeBox
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                label: qsTr("Режим")
                enabled: !pipeline.running
                currentIndex: Math.max(0, page.modeList.indexOf(pipeline.mode))
                onCurrentIndexChanged: {
                    if (currentIndex >= 0 && !pipeline.running)
                        pipeline.mode = page.modeList[currentIndex]
                }
                menu: ContextMenu {
                    Repeater {
                        model: page.modeList
                        MenuItem { text: modelData }
                    }
                }
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.WordWrap
                color: Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                text: page.modeDescription(pipeline.mode)
            }

            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                text: pipeline.running
                      ? qsTr("Остановить")
                      : qsTr("Запустить %1").arg(pipeline.mode)
                onClicked: pipeline.running ? pipeline.stop() : pipeline.start()
            }

            Label {
                x: Theme.horizontalPageMargin
                width: parent.width - 2 * Theme.horizontalPageMargin
                wrapMode: Text.WordWrap
                color: Theme.highlightColor
                text: pipeline.statusMessage.length > 0
                      ? pipeline.statusMessage
                      : qsTr("Запустите camera_bridge и central_server на хосте, затем нажмите «Запустить».")
            }

            SectionHeader { text: qsTr("Детекции на кадре") }

            Label {
                x: Theme.horizontalPageMargin
                visible: pipeline.lastDetections.length === 0
                color: Theme.secondaryColor
                font.pixelSize: Theme.fontSizeSmall
                text: qsTr("Нет данных")
            }

            Repeater {
                model: pipeline.lastDetections
                delegate: ListItem {
                    width: page.width
                    contentHeight: Theme.itemSizeSmall
                    Label {
                        x: Theme.horizontalPageMargin
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.class_name + "  "
                              + Math.round(modelData.confidence * 100) + "%"
                        color: Theme.primaryColor
                    }
                }
            }

            DebugConsole {
                id: debugPanel
                width: parent.width
            }

            Item { width: 1; height: Theme.paddingLarge }
        }
    }
}
