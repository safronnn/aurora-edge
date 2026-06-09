#include "resultsender.h"

#include <QNetworkReply>

ResultSender::ResultSender(QObject *parent)
    : QObject(parent)
{
}

void ResultSender::setServerUrl(const QUrl &url)
{
    if (m_serverUrl == url) {
        return;
    }
    m_serverUrl = url;
    emit serverUrlChanged();
}

void ResultSender::postPayload(const QByteArray &body, bool qtCompressed, int rawJsonBytes)
{
    if (!m_serverUrl.isValid()) {
        emit error(QStringLiteral("URL сервера не задан"));
        emit uploadFinished(0, 0.0, false);
        return;
    }
    QNetworkRequest req(m_serverUrl);
    if (qtCompressed) {
        req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/octet-stream"));
        req.setRawHeader("X-Qt-Compressed", "1");
        req.setRawHeader("X-Raw-Json-Bytes", QByteArray::number(rawJsonBytes));
    } else {
        req.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    }
    m_lastWireBytes = body.size();
    m_uploadTimer.start();
    QNetworkReply *reply = m_nam.post(req, body);
    connect(reply, &QNetworkReply::finished, this, &ResultSender::onFinished);
}

void ResultSender::onFinished()
{
    auto *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply) {
        return;
    }
    const double ms = static_cast<double>(m_uploadTimer.elapsed());
    const bool ok = reply->error() == QNetworkReply::NoError
                    && reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() < 400;
    if (!ok) {
        const int code = static_cast<int>(reply->error());
        const int http = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        emit error(QStringLiteral("HTTP: %1, код Qt=%2, HTTP=%3")
                       .arg(reply->errorString())
                       .arg(code)
                       .arg(http));
    }
    emit uploadFinished(m_lastWireBytes, ms, ok);
    reply->deleteLater();
}
