#include "streampipeline.h"

#include <algorithm>

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace {

constexpr int kAdaptiveWindow = 8;
// M3 калибруется под БЮДЖЕТ РЕАЛЬНОГО ВРЕМЕНИ канала, а не под абсолютные мс.
// Сигнал — полный e2e RTT (включает смоделированную задержку канала, см. onUploadFinished),
// а не время POST к localhost. Бюджет одного кадра при 8 fps = 125 мс; когда средний RTT
// устойчиво превышает ~1.5x бюджета — канал не вытягивает реальное время, режем частоту.
constexpr double kRealtimeBudgetMs = 125.0;          // 1000/fps при fps=8
constexpr double kAdaptiveSlowMs = 1.5 * kRealtimeBudgetMs;     // 187.5 мс → пропуск каждого 2-го
constexpr double kAdaptiveVerySlowMs = 2.5 * kRealtimeBudgetMs; // 312.5 мс → пропуск каждого 3-го

} // namespace

StreamPipeline::StreamPipeline(QObject *parent)
    : QObject(parent)
{
    connect(&m_receiver, &FrameReceiver::frameReceived, this, &StreamPipeline::onFrame);
    connect(&m_receiver, &FrameReceiver::error, this, &StreamPipeline::onReceiverError);
    connect(&m_receiver, &FrameReceiver::connectedChanged, this, &StreamPipeline::onConnectedChanged);
    connect(&m_sender, &ResultSender::uploadFinished, this, &StreamPipeline::onUploadFinished);
    connect(&m_sender, &ResultSender::error, this, &StreamPipeline::onSenderError);
}

void StreamPipeline::setCameraHost(const QString &host)
{
    m_receiver.setHost(host);
    emit cameraHostChanged();
}

void StreamPipeline::setCameraPort(int port)
{
    m_receiver.setPort(port);
    emit cameraPortChanged();
}

void StreamPipeline::setServerUrl(const QUrl &url)
{
    m_sender.setServerUrl(url);
    emit serverUrlChanged();
}

void StreamPipeline::setMode(const QString &mode)
{
    if (m_mode == mode) {
        return;
    }
    m_mode = mode;
    emit modeChanged();
}

void StreamPipeline::setLinkProfile(const QString &profile)
{
    const QString p = profile.trimmed().toUpper();
    if (m_linkProfile == p) {
        return;
    }
    m_linkProfile = p;
    m_link = linkProfileFromCode(p);
}

void StreamPipeline::resetSessionStats()
{
    m_framesReceived = 0;
    m_framesProcessed = 0;
    m_framesSkipped = 0;
    m_framesBuffered = 0;
    m_bytesSent = 0;
    m_storeQueue.clear();
    m_inflight = WirePayload{};
    m_adaptiveCounter = 0;
    m_lastFingerprint.clear();
    m_uploadSamples.clear();
    m_avgUploadMs = 0.0;
    m_pendingClientE2eMs = 0.0;
    emit statsChanged();
}

void StreamPipeline::start()
{
    if (m_running) {
        return;
    }
    if (!m_detector) {
        emit error(QStringLiteral("Detector не инициализирован"));
        return;
    }
    if (!m_detector->ready() && !m_detector->loadModel()) {
        setStatus(QStringLiteral("Не удалось загрузить модель"));
        return;
    }
    resetSessionStats();
    m_linkTimer.start();
    m_running = true;
    m_busy = false;
    emit runningChanged();
    setStatus(QStringLiteral("Режим %1 — подключение к мосту…").arg(m_mode));
    m_receiver.connectToBridge();
}

void StreamPipeline::stop()
{
    if (!m_running) {
        return;
    }
    m_running = false;
    m_busy = false;
    m_receiver.disconnectFromBridge();
    emit runningChanged();
    setStatus(QStringLiteral("Остановлено"));
}

void StreamPipeline::onConnectedChanged()
{
    emit cameraConnectedChanged();
    if (m_receiver.isConnected()) {
        setStatus(QStringLiteral("Камера подключена (%1), ожидание кадров…").arg(m_mode));
    }
}

bool StreamPipeline::usesCompression() const
{
    return m_mode == QLatin1String("M2") || m_mode == QLatin1String("Sigma");
}

bool StreamPipeline::usesAdaptive() const
{
    return m_mode == QLatin1String("M3") || m_mode == QLatin1String("Sigma");
}

bool StreamPipeline::usesPriority() const
{
    return m_mode == QLatin1String("M4") || m_mode == QLatin1String("Sigma");
}

bool StreamPipeline::usesEventDriven() const
{
    return m_mode == QLatin1String("M5") || m_mode == QLatin1String("Sigma");
}

bool StreamPipeline::usesStoreForward() const
{
    return m_mode == QLatin1String("M6");
}

StreamPipeline::WirePayload StreamPipeline::makeWirePayload(const QByteArray &jsonBody) const
{
    WirePayload payload;
    if (usesCompression()) {
        payload.body = qCompress(jsonBody, 9);
        payload.qtCompressed = true;
        payload.rawJsonBytes = jsonBody.size();
    } else {
        payload.body = jsonBody;
        payload.qtCompressed = false;
        payload.rawJsonBytes = jsonBody.size();
    }
    return payload;
}

void StreamPipeline::enqueuePayload(const WirePayload &payload)
{
    if (m_storeQueue.size() >= kMaxStoreQueue) {
        m_storeQueue.dequeue();
    }
    m_storeQueue.enqueue(payload);
    ++m_framesBuffered;
    setStatus(QStringLiteral("M6: буфер %1 пакетов (потеря/обрыв uplink)")
                  .arg(m_storeQueue.size()));
    emit statsChanged();
}

void StreamPipeline::postWirePayload(const WirePayload &payload)
{
    m_inflight = payload;
    if (payload.qtCompressed) {
        m_sender.postPayload(payload.body, true, payload.rawJsonBytes);
    } else {
        m_sender.postPayload(payload.body, false, payload.rawJsonBytes);
    }
}

void StreamPipeline::deliverPayload(const WirePayload &payload)
{
    m_lastWireBytes = payload.body.size();
    m_lastJsonBytes = payload.rawJsonBytes;

    if (linkProfileActive(m_linkProfile)) {
        const double elapsedSec = m_linkTimer.isValid() ? m_linkTimer.elapsed() / 1000.0 : 0.0;
        if (simulateMaybeDrop(m_link, elapsedSec)) {
            if (usesStoreForward()) {
                enqueuePayload(payload);
                m_busy = false;
                return;
            }
            ++m_framesSkipped;
            setStatus(QStringLiteral("%1: потеря uplink (%2)").arg(m_mode).arg(m_linkProfile));
            emit statsChanged();
            m_busy = false;
            return;
        }
        simulateUplink(m_link, m_lastWireBytes);
    }

    postWirePayload(payload);
}

void StreamPipeline::sendPayload(const QByteArray &jsonBody)
{
    deliverPayload(makeWirePayload(jsonBody));
}

bool StreamPipeline::tryFlushStoreQueue()
{
    if (!usesStoreForward() || m_storeQueue.isEmpty() || m_busy) {
        return false;
    }
    m_busy = true;
    m_e2eTimer.start();
    const WirePayload next = m_storeQueue.dequeue();
    m_lastWireBytes = next.body.size();
    m_lastJsonBytes = next.rawJsonBytes;
    deliverPayload(next);
    setStatus(QStringLiteral("M6: отправка из буфера, осталось %1").arg(m_storeQueue.size()));
    emit statsChanged();
    return true;
}

QVariantList StreamPipeline::filterDetections(const QVariantList &detections) const
{
    if (!usesPriority()) {
        return detections;
    }

    struct Ranked {
        QVariantMap map;
        double score = 0.0;
    };
    QVector<Ranked> ranked;
    ranked.reserve(detections.size());

    for (const QVariant &v : detections) {
        const QVariantMap m = v.toMap();
        const int classId = m.value(QStringLiteral("class_id")).toInt();
        const double conf = m.value(QStringLiteral("confidence")).toDouble();
        const bool person = classId == 0;
        if (!person && conf < 0.55) {
            continue;
        }
        Ranked r;
        r.map = m;
        r.score = conf + (person ? 0.25 : 0.0);
        ranked.append(r);
    }

    std::sort(ranked.begin(), ranked.end(), [](const Ranked &a, const Ranked &b) {
        return a.score > b.score;
    });

    const int limit = 8;
    QVariantList out;
    for (int i = 0; i < ranked.size() && i < limit; ++i) {
        out.append(ranked.at(i).map);
    }
    if (out.isEmpty() && !detections.isEmpty()) {
        out.append(detections.first());
    }
    return out;
}

QString StreamPipeline::detectionsFingerprint(const QVariantList &detections) const
{
    QJsonArray arr;
    for (const QVariant &v : detections) {
        const QVariantMap m = v.toMap();
        QJsonObject o;
        o.insert(QStringLiteral("c"), m.value(QStringLiteral("class_id")).toInt());
        o.insert(QStringLiteral("x"), m.value(QStringLiteral("x")).toInt());
        o.insert(QStringLiteral("y"), m.value(QStringLiteral("y")).toInt());
        o.insert(QStringLiteral("x2"), m.value(QStringLiteral("x2")).toInt());
        o.insert(QStringLiteral("y2"), m.value(QStringLiteral("y2")).toInt());
        arr.append(o);
    }
    return QString::fromUtf8(QJsonDocument(arr).toJson(QJsonDocument::Compact));
}

bool StreamPipeline::shouldSkipAdaptive() const
{
    if (!usesAdaptive()) {
        return false;
    }
    int skipEvery = 1;
    if (m_avgUploadMs >= kAdaptiveVerySlowMs) {
        skipEvery = 3;
    } else if (m_avgUploadMs >= kAdaptiveSlowMs) {
        skipEvery = 2;
    }
    return skipEvery > 1 && (m_adaptiveCounter % skipEvery) != 0;
}

void StreamPipeline::updateUploadStats(double uploadMs)
{
    m_uploadSamples.append(uploadMs);
    while (m_uploadSamples.size() > kAdaptiveWindow) {
        m_uploadSamples.removeFirst();
    }
    double sum = 0.0;
    for (double v : m_uploadSamples) {
        sum += v;
    }
    m_avgUploadMs = m_uploadSamples.isEmpty() ? 0.0 : sum / m_uploadSamples.size();
}

QByteArray StreamPipeline::buildJsonBody(const QVariantList &detections, int jpegBytes) const
{
    QJsonArray arr;
    for (const QVariant &v : detections) {
        const QVariantMap m = v.toMap();
        QJsonObject o;
        o.insert(QStringLiteral("class_id"), m.value(QStringLiteral("class_id")).toInt());
        o.insert(QStringLiteral("class_name"), m.value(QStringLiteral("class_name")).toString());
        o.insert(QStringLiteral("confidence"), m.value(QStringLiteral("confidence")).toDouble());
        o.insert(QStringLiteral("x"), m.value(QStringLiteral("x")).toInt());
        o.insert(QStringLiteral("y"), m.value(QStringLiteral("y")).toInt());
        o.insert(QStringLiteral("x2"), m.value(QStringLiteral("x2")).toInt());
        o.insert(QStringLiteral("y2"), m.value(QStringLiteral("y2")).toInt());
        arr.append(o);
    }
    QJsonObject root;
    root.insert(QStringLiteral("mode"), m_mode);
    root.insert(QStringLiteral("frame_id"), m_framesProcessed + 1);
    root.insert(QStringLiteral("infer_ms"), m_lastInferMs);
    root.insert(QStringLiteral("jpeg_bytes"), jpegBytes);
    root.insert(QStringLiteral("client_e2e_ms"), m_pendingClientE2eMs);
    root.insert(QStringLiteral("compressed"), usesCompression());
    root.insert(QStringLiteral("detections"), arr);
    return QJsonDocument(root).toJson(QJsonDocument::Compact);
}

void StreamPipeline::onFrame(const QByteArray &jpeg)
{
    if (!m_running || !m_detector) {
        return;
    }
    if (m_busy && !usesStoreForward()) {
        return;
    }
    if (usesStoreForward() && !m_busy && !m_storeQueue.isEmpty()) {
        tryFlushStoreQueue();
        if (m_busy) {
            return;
        }
    }
    m_e2eTimer.start();
    m_lastJpegBytes = jpeg.size();
    ++m_framesReceived;

    const QVariantList rawDetections = m_detector->detectJpeg(jpeg);
    m_lastInferMs = m_detector->inferMs();
    const QVariantList detections = filterDetections(rawDetections);
    m_lastDetections = detections;
    emit lastDetectionsChanged();

    ++m_adaptiveCounter;

    if (usesEventDriven()) {
        const QString fp = detectionsFingerprint(detections);
        if (!m_lastFingerprint.isEmpty() && fp == m_lastFingerprint) {
            ++m_framesSkipped;
            setStatus(QStringLiteral("M5: сцена без изменений, пропуск кадра %1")
                          .arg(m_framesReceived));
            emit statsChanged();
            return;
        }
        m_lastFingerprint = fp;
    }

    if (shouldSkipAdaptive()) {
        ++m_framesSkipped;
        setStatus(QStringLiteral("M3: uplink медленный (avg %1 мс), пропуск")
                      .arg(m_avgUploadMs, 0, 'f', 0));
        emit statsChanged();
        return;
    }

    m_pendingClientE2eMs = static_cast<double>(m_e2eTimer.elapsed());
    const QByteArray jsonBody = buildJsonBody(detections, jpeg.size());
    const WirePayload payload = makeWirePayload(jsonBody);

    if (m_busy && usesStoreForward()) {
        enqueuePayload(payload);
        emit statsChanged();
        return;
    }

    if (usesStoreForward() && !m_storeQueue.isEmpty()) {
        enqueuePayload(payload);
        tryFlushStoreQueue();
        emit statsChanged();
        return;
    }

    m_busy = true;
    deliverPayload(payload);
    emit statsChanged();
}

void StreamPipeline::onUploadFinished(qint64 wireBytes, double uploadMs, bool ok)
{
    m_lastUploadMs = uploadMs;
    m_lastE2eMs = static_cast<double>(m_e2eTimer.elapsed());
    m_pendingClientE2eMs = m_lastE2eMs;
    // M3 регулируется по полному e2e RTT (infer + смоделированный канал + POST),
    // а не по времени POST к localhost: только e2e отражает реальную задержку канала.
    updateUploadStats(m_lastE2eMs);

    if (ok) {
        ++m_framesProcessed;
        m_bytesSent += wireBytes;
        const QString compressNote = usesCompression()
            ? QStringLiteral(" wire %1 B (JSON %2 B)")
                  .arg(wireBytes)
                  .arg(m_lastJsonBytes)
            : QStringLiteral(" JSON %1 B").arg(wireBytes);
        setStatus(QStringLiteral("%1 кадр %2: infer %3 мс, uplink %4 мс,%5")
                      .arg(m_mode)
                      .arg(m_framesProcessed)
                      .arg(m_lastInferMs, 0, 'f', 1)
                      .arg(m_lastUploadMs, 0, 'f', 1)
                      .arg(compressNote));
    } else if (usesStoreForward()) {
        enqueuePayload(m_inflight);
        setStatus(QStringLiteral("M6: ошибка POST, пакет в буфере"));
    } else {
        setStatus(QStringLiteral("Ошибка отправки на сервер"));
    }
    emit statsChanged();
    m_busy = false;
    if (tryFlushStoreQueue()) {
        return;
    }
}

void StreamPipeline::onReceiverError(const QString &msg)
{
    emit error(msg);
    setStatus(msg);
}

void StreamPipeline::onSenderError(const QString &msg)
{
    emit error(msg);
}

void StreamPipeline::setStatus(const QString &msg)
{
    if (m_statusMessage == msg) {
        return;
    }
    m_statusMessage = msg;
    emit statusMessageChanged();
}
