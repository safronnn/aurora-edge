import QtQuick 2.6
import Sailfish.Silica 1.0
import ru.petrsu.auroraedge 1.0

import "pages"
import "cover"
import "components"

ApplicationWindow
{
    id: app

    Detector {
        id: detector
        onError: console.warn("Detector error:", message)
    }

    StreamPipeline {
        id: pipeline
        detector: detector
        onError: console.warn("Pipeline error:", message)
    }

    initialPage: Component { StreamPage { } }
    cover: Component { CoverPage { } }
    allowedOrientations: defaultAllowedOrientations
}
