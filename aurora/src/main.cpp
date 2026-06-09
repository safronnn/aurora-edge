#include <QtQuick>
#include <QtQml>
#include <QGuiApplication>
#include <QQuickView>
#include <QQmlContext>
#include <QScopedPointer>

#include <auroraapp/auroraapp.h>

#include "bench_runner.h"
#include "detector.h"
#include "streampipeline.h"

int main(int argc, char *argv[])
{
    for (int i = 1; i < argc; ++i) {
        if (qstrcmp(argv[i], "--benchmark") == 0) {
            return runHeadlessBenchmark(argc, argv);
        }
    }

    QScopedPointer<QGuiApplication> application(Aurora::Application::application(argc, argv));
    application->setOrganizationName(QStringLiteral("ru.petrsu.auroraedge"));
    application->setApplicationName(QStringLiteral("ru.petrsu.auroraedge"));

    qmlRegisterType<Detector>("ru.petrsu.auroraedge", 1, 0, "Detector");
    qmlRegisterType<StreamPipeline>("ru.petrsu.auroraedge", 1, 0, "StreamPipeline");

    QScopedPointer<QQuickView> view(Aurora::Application::createView());
    view->setSource(Aurora::Application::pathTo(QStringLiteral("qml/ru.petrsu.auroraedge.qml")));
    view->show();

    return application->exec();
}
