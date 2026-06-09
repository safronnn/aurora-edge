#ifndef RESULTSENDER_H
#define RESULTSENDER_H

#include <QElapsedTimer>
#include <QNetworkAccessManager>
#include <QObject>
#include <QUrl>

// HTTP POST на central_server (/api/result).
class ResultSender : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QUrl serverUrl READ serverUrl WRITE setServerUrl NOTIFY serverUrlChanged)

public:
    explicit ResultSender(QObject *parent = nullptr);

    QUrl serverUrl() const { return m_serverUrl; }
    void setServerUrl(const QUrl &url);

    void postPayload(const QByteArray &body, bool qtCompressed, int rawJsonBytes);

signals:
    void serverUrlChanged();
    void uploadFinished(qint64 wireBytes, double uploadMs, bool ok);
    void error(const QString &message);

private slots:
    void onFinished();

private:
    QNetworkAccessManager m_nam;
    QUrl m_serverUrl = QUrl(QStringLiteral("http://10.0.2.2:9200/api/result"));
    QElapsedTimer m_uploadTimer;
    qint64 m_lastWireBytes = 0;
};

#endif // RESULTSENDER_H
