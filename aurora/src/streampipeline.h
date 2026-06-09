#ifndef STREAMPIPELINE_H
#define STREAMPIPELINE_H

#include <QElapsedTimer>
#include <QObject>
#include <QQueue>
#include <QUrl>
#include <QVariantList>

#include "detector.h"
#include "linkprofile.h"
#include "framereceiver.h"
#include "resultsender.h"

// Конвейер edge: кадр с camera_bridge → detectJpeg → методы M1…M5 → uplink.
class StreamPipeline : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Detector *detector READ detector WRITE setDetector)
    Q_PROPERTY(bool running READ running NOTIFY runningChanged)
    Q_PROPERTY(QString cameraHost READ cameraHost WRITE setCameraHost NOTIFY cameraHostChanged)
    Q_PROPERTY(int cameraPort READ cameraPort WRITE setCameraPort NOTIFY cameraPortChanged)
    Q_PROPERTY(QUrl serverUrl READ serverUrl WRITE setServerUrl NOTIFY serverUrlChanged)
    Q_PROPERTY(QString mode READ mode WRITE setMode NOTIFY modeChanged)
    Q_PROPERTY(int framesReceived READ framesReceived NOTIFY statsChanged)
    Q_PROPERTY(int framesProcessed READ framesProcessed NOTIFY statsChanged)
    Q_PROPERTY(int framesSkipped READ framesSkipped NOTIFY statsChanged)
    Q_PROPERTY(int framesBuffered READ framesBuffered NOTIFY statsChanged)
    Q_PROPERTY(qint64 bytesSent READ bytesSent NOTIFY statsChanged)
    Q_PROPERTY(double lastInferMs READ lastInferMs NOTIFY statsChanged)
    Q_PROPERTY(double lastUploadMs READ lastUploadMs NOTIFY statsChanged)
    Q_PROPERTY(double lastE2eMs READ lastE2eMs NOTIFY statsChanged)
    Q_PROPERTY(int lastJpegBytes READ lastJpegBytes NOTIFY statsChanged)
    Q_PROPERTY(int lastJsonBytes READ lastJsonBytes NOTIFY statsChanged)
    Q_PROPERTY(int lastWireBytes READ lastWireBytes NOTIFY statsChanged)
    Q_PROPERTY(double avgUploadMs READ avgUploadMs NOTIFY statsChanged)
    Q_PROPERTY(QVariantList lastDetections READ lastDetections NOTIFY lastDetectionsChanged)
    Q_PROPERTY(QString statusMessage READ statusMessage NOTIFY statusMessageChanged)
    Q_PROPERTY(bool cameraConnected READ cameraConnected NOTIFY cameraConnectedChanged)

public:
    explicit StreamPipeline(QObject *parent = nullptr);

    Detector *detector() const { return m_detector; }
    void setDetector(Detector *detector) { m_detector = detector; }

    bool running() const { return m_running; }
    QString cameraHost() const { return m_receiver.host(); }
    int cameraPort() const { return m_receiver.port(); }
    QUrl serverUrl() const { return m_sender.serverUrl(); }
    QString mode() const { return m_mode; }
    int framesReceived() const { return m_framesReceived; }
    int framesProcessed() const { return m_framesProcessed; }
    int framesSkipped() const { return m_framesSkipped; }
    int framesBuffered() const { return m_framesBuffered; }
    qint64 bytesSent() const { return m_bytesSent; }
    double lastInferMs() const { return m_lastInferMs; }
    double lastUploadMs() const { return m_lastUploadMs; }
    double lastE2eMs() const { return m_lastE2eMs; }
    int lastJpegBytes() const { return m_lastJpegBytes; }
    int lastJsonBytes() const { return m_lastJsonBytes; }
    int lastWireBytes() const { return m_lastWireBytes; }
    double avgUploadMs() const { return m_avgUploadMs; }
    QVariantList lastDetections() const { return m_lastDetections; }
    QString statusMessage() const { return m_statusMessage; }
    bool cameraConnected() const { return m_receiver.isConnected(); }

    void setCameraHost(const QString &host);
    void setCameraPort(int port);
    void setServerUrl(const QUrl &url);
    void setMode(const QString &mode);
    void setLinkProfile(const QString &profile);

    Q_INVOKABLE void start();
    Q_INVOKABLE void stop();

signals:
    void runningChanged();
    void cameraHostChanged();
    void cameraPortChanged();
    void serverUrlChanged();
    void modeChanged();
    void statsChanged();
    void lastDetectionsChanged();
    void statusMessageChanged();
    void cameraConnectedChanged();
    void error(const QString &message);

private slots:
    void onFrame(const QByteArray &jpeg);
    void onUploadFinished(qint64 wireBytes, double uploadMs, bool ok);
    void onReceiverError(const QString &msg);
    void onSenderError(const QString &msg);
    void onConnectedChanged();

private:
    void setStatus(const QString &msg);
    void resetSessionStats();
    bool usesCompression() const;
    bool usesAdaptive() const;
    bool usesPriority() const;
    bool usesEventDriven() const;
    bool usesStoreForward() const;
    struct WirePayload {
        QByteArray body;
        bool qtCompressed = false;
        int rawJsonBytes = 0;
    };
    WirePayload makeWirePayload(const QByteArray &jsonBody) const;
    void enqueuePayload(const WirePayload &payload);
    bool tryFlushStoreQueue();
    void postWirePayload(const WirePayload &payload);
    void deliverPayload(const WirePayload &payload);
    QVariantList filterDetections(const QVariantList &detections) const;
    QString detectionsFingerprint(const QVariantList &detections) const;
    bool shouldSkipAdaptive() const;
    void updateUploadStats(double uploadMs);
    QByteArray buildJsonBody(const QVariantList &detections, int jpegBytes) const;
    void sendPayload(const QByteArray &jsonBody);

    Detector *m_detector = nullptr;
    FrameReceiver m_receiver;
    ResultSender m_sender;
    bool m_running = false;
    bool m_busy = false;
    QString m_mode = QStringLiteral("M1");
    QString m_linkProfile = QStringLiteral("P0");
    LinkProfile m_link = linkProfileFromCode(QStringLiteral("P0"));
    int m_framesReceived = 0;
    int m_framesProcessed = 0;
    int m_framesSkipped = 0;
    int m_framesBuffered = 0;
    qint64 m_bytesSent = 0;
    QQueue<WirePayload> m_storeQueue;
    WirePayload m_inflight;
    static constexpr int kMaxStoreQueue = 512;
    double m_lastInferMs = 0.0;
    double m_lastUploadMs = 0.0;
    double m_lastE2eMs = 0.0;
    double m_pendingClientE2eMs = 0.0;
    double m_avgUploadMs = 0.0;
    int m_lastJpegBytes = 0;
    int m_lastJsonBytes = 0;
    int m_lastWireBytes = 0;
    int m_adaptiveCounter = 0;
    QVariantList m_lastDetections;
    QString m_lastFingerprint;
    QString m_statusMessage;
    QElapsedTimer m_e2eTimer;
    QElapsedTimer m_linkTimer;
    QList<double> m_uploadSamples;
};

#endif // STREAMPIPELINE_H
