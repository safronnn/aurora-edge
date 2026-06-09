#ifndef FRAMERECEIVER_H
#define FRAMERECEIVER_H

#include <QByteArray>
#include <QObject>
#include <QTcpSocket>

// TCP-клиент: читает кадры [4 байта BE длина][JPEG] от camera_bridge.py.
class FrameReceiver : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString host READ host WRITE setHost NOTIFY hostChanged)
    Q_PROPERTY(int port READ port WRITE setPort NOTIFY portChanged)
    Q_PROPERTY(bool connected READ isConnected NOTIFY connectedChanged)

public:
    explicit FrameReceiver(QObject *parent = nullptr);

    QString host() const { return m_host; }
    int port() const { return m_port; }
    bool isConnected() const;

    void setHost(const QString &host);
    void setPort(int port);

    Q_INVOKABLE void connectToBridge();
    Q_INVOKABLE void disconnectFromBridge();

signals:
    void hostChanged();
    void portChanged();
    void connectedChanged();
    void frameReceived(const QByteArray &jpeg);
    void error(const QString &message);

private slots:
    void onConnected();
    void onDisconnected();
    void onReadyRead();
    void onSocketError(QAbstractSocket::SocketError code);

private:
    void tryReadFrame();

    QTcpSocket m_socket;
    QString m_host = QStringLiteral("10.0.2.2");
    int m_port = 9100;
    QByteArray m_buffer;
    quint32 m_pendingLength = 0;
    bool m_haveLength = false;
};

#endif // FRAMERECEIVER_H
