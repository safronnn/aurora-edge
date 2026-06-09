import QtQuick 2.6
import Sailfish.Silica 1.0

// Сворачиваемая панель технических метрик.
Column {
    id: root
    width: parent.width
    spacing: 0

    property bool expanded: false
    property int maxBodyHeight: Theme.itemSizeLarge * 8

    function setLine(key, value) {
        for (var i = 0; i < linesModel.count; ++i) {
            if (linesModel.get(i).key === key) {
                linesModel.setProperty(i, "value", value)
                return
            }
        }
        linesModel.append({ "key": key, "value": value })
    }

    ListModel {
        id: linesModel
    }

    ListItem {
        width: parent.width
        contentHeight: Theme.itemSizeMedium
        onClicked: root.expanded = !root.expanded

        Label {
            anchors.verticalCenter: parent.verticalCenter
            x: Theme.horizontalPageMargin
            text: (root.expanded ? "▼ " : "▶ ") + qsTr("Консоль отладки")
            color: Theme.highlightColor
        }
    }

    Rectangle {
        width: parent.width
        visible: root.expanded
        height: visible
               ? Math.min(debugColumn.height + 2 * Theme.paddingSmall, root.maxBodyHeight)
               : 0
        color: Theme.highlightBackgroundColor

        SilicaFlickable {
            id: debugFlick
            anchors.fill: parent
            anchors.margins: Theme.paddingSmall
            contentHeight: debugColumn.height
            clip: true

            Column {
                id: debugColumn
                width: debugFlick.width
                spacing: Theme.paddingSmall

                Repeater {
                    model: linesModel
                    delegate: Label {
                        width: debugColumn.width
                        wrapMode: Text.Wrap
                        font.pixelSize: Theme.fontSizeTiny
                        color: Theme.secondaryColor
                        text: model.key + ": " + model.value
                    }
                }
            }
        }
    }
}
