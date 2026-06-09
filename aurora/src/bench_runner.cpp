#include "bench_runner.h"

#include "detector.h"
#include "streampipeline.h"

#include <QCommandLineParser>
#include <QCoreApplication>
#include <QTimer>
#include <QUrl>

int runHeadlessBenchmark(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    QCoreApplication::setOrganizationName(QStringLiteral("ru.petrsu.auroraedge"));
    QCoreApplication::setApplicationName(QStringLiteral("ru.petrsu.auroraedge"));

    QCommandLineParser parser;
    parser.setApplicationDescription(QStringLiteral("Aurora Edge — headless benchmark (OBS→bridge→Аврора→server)"));
    parser.addHelpOption();
    parser.addOption(QCommandLineOption(QStringLiteral("benchmark"), QStringLiteral("Headless benchmark (internal)")));

    QCommandLineOption modeOpt(QStringList{QStringLiteral("m"), QStringLiteral("mode")},
                               QStringLiteral("Режим M1…Sigma"),
                               QStringLiteral("mode"),
                               QStringLiteral("M1"));
    QCommandLineOption secsOpt(QStringList{QStringLiteral("s"), QStringLiteral("secs")},
                               QStringLiteral("Длительность прогона, с"),
                               QStringLiteral("seconds"),
                               QStringLiteral("60"));
    QCommandLineOption warmupOpt(QStringList{QStringLiteral("w"), QStringLiteral("warmup")},
                                 QStringLiteral("Прогрев до старта, с"),
                                 QStringLiteral("seconds"),
                                 QStringLiteral("5"));
    QCommandLineOption hostOpt(QStringList{QStringLiteral("H"), QStringLiteral("camera-host")},
                               QStringLiteral("Хост camera_bridge"),
                               QStringLiteral("host"),
                               QStringLiteral("10.0.2.2"));
    QCommandLineOption portOpt(QStringList{QStringLiteral("P"), QStringLiteral("camera-port")},
                               QStringLiteral("Порт camera_bridge"),
                               QStringLiteral("port"),
                               QStringLiteral("9100"));
    QCommandLineOption urlOpt(QStringList{QStringLiteral("u"), QStringLiteral("server-url")},
                              QStringLiteral("URL POST /api/result"),
                              QStringLiteral("url"),
                              QStringLiteral("http://10.0.2.2:9200/api/result"));
    QCommandLineOption linkOpt(QStringList{QStringLiteral("link-profile"), QStringLiteral("L")},
                               QStringLiteral("Профиль uplink P0–P6 (программная модель, если netem недоступен)"),
                               QStringLiteral("profile"),
                               QStringLiteral("P0"));

    parser.addOption(modeOpt);
    parser.addOption(secsOpt);
    parser.addOption(warmupOpt);
    parser.addOption(hostOpt);
    parser.addOption(portOpt);
    parser.addOption(urlOpt);
    parser.addOption(linkOpt);
    parser.process(app);

    Detector detector;
    StreamPipeline pipeline;
    pipeline.setDetector(&detector);
    pipeline.setMode(parser.value(modeOpt));
    pipeline.setLinkProfile(parser.value(linkOpt));
    pipeline.setCameraHost(parser.value(hostOpt));
    pipeline.setCameraPort(parser.value(portOpt).toInt());
    pipeline.setServerUrl(QUrl(parser.value(urlOpt)));

    const int warmupMs = qMax(0, static_cast<int>(parser.value(warmupOpt).toDouble() * 1000.0));
    const int durationMs = qMax(1, static_cast<int>(parser.value(secsOpt).toDouble() * 1000.0));

    QTimer warmupTimer;
    warmupTimer.setSingleShot(true);
    QObject::connect(&warmupTimer, &QTimer::timeout, &pipeline, &StreamPipeline::start);
    warmupTimer.start(qMax(warmupMs, 500));

    QTimer stopTimer;
    stopTimer.setSingleShot(true);
    QObject::connect(&stopTimer, &QTimer::timeout, [&]() {
        pipeline.stop();
        fprintf(stderr,
                "bench: mode=%s recv=%d sent=%d skip=%d stored=%d uplink_B=%lld status=%s\n",
                qPrintable(pipeline.mode()),
                pipeline.framesReceived(),
                pipeline.framesProcessed(),
                pipeline.framesSkipped(),
                pipeline.framesBuffered(),
                static_cast<long long>(pipeline.bytesSent()),
                qPrintable(pipeline.statusMessage()));
        app.quit();
    });
    stopTimer.start(warmupMs + durationMs);

    return app.exec();
}
