#include "framereceiver.h"

#include <QtEndian>

FrameReceiver::FrameReceiver(QObject *parent)
    : QObject(parent)
{
    connect(&m_socket, &QTcpSocket::connected, this, &FrameReceiver::onConnected);
    connect(&m_socket, &QTcpSocket::disconnected, this, &FrameReceiver::onDisconnected);
    connect(&m_socket, &QTcpSocket::readyRead, this, &FrameReceiver::onReadyRead);
#if QT_VERSION >= QT_VERSION_CHECK(5, 15, 0)
    connect(&m_socket, &QAbstractSocket::errorOccurred, this, &FrameReceiver::onSocketError);
#else
    connect(&m_socket,
            static_cast<void (QAbstractSocket::*)(QAbstractSocket::SocketError)>(&QAbstractSocket::error),
            this, &FrameReceiver::onSocketError);
#endif
}

bool FrameReceiver::isConnected() const
{
    return m_socket.state() == QAbstractSocket::ConnectedState;
}

void FrameReceiver::setHost(const QString &host)
{
    if (m_host == host) {
        return;
    }
    m_host = host;
    emit hostChanged();
}

void FrameReceiver::setPort(int port)
{
    if (m_port == port) {
        return;
    }
    m_port = port;
    emit portChanged();
}

void FrameReceiver::connectToBridge()
{
    if (isConnected()) {
        return;
    }
    m_buffer.clear();
    m_haveLength = false;
    m_pendingLength = 0;
    m_socket.connectToHost(m_host, static_cast<quint16>(m_port));
}

void FrameReceiver::disconnectFromBridge()
{
    m_socket.disconnectFromHost();
}

void FrameReceiver::onConnected()
{
    emit connectedChanged();
}

void FrameReceiver::onDisconnected()
{
    emit connectedChanged();
}

void FrameReceiver::onSocketError(QAbstractSocket::SocketError)
{
    if (m_socket.error() == QAbstractSocket::RemoteHostClosedError) {
        return;
    }
    emit error(QStringLiteral("TCP %1:%2 — %3")
                   .arg(m_host)
                   .arg(m_port)
                   .arg(m_socket.errorString()));
}

void FrameReceiver::onReadyRead()
{
    m_buffer.append(m_socket.readAll());
    tryReadFrame();
}

void FrameReceiver::tryReadFrame()
{
    while (true) {
        if (!m_haveLength) {
            if (m_buffer.size() < 4) {
                return;
            }
            const uchar *p = reinterpret_cast<const uchar *>(m_buffer.constData());
            m_pendingLength = qFromBigEndian<quint32>(p);
            m_buffer.remove(0, 4);
            m_haveLength = true;
            if (m_pendingLength == 0 || m_pendingLength > 20 * 1024 * 1024) {
                emit error(QStringLiteral("Некорректная длина кадра: %1").arg(m_pendingLength));
                disconnectFromBridge();
                return;
            }
        }
        if (static_cast<quint32>(m_buffer.size()) < m_pendingLength) {
            return;
        }
        const QByteArray jpeg = m_buffer.left(static_cast<int>(m_pendingLength));
        m_buffer.remove(0, static_cast<int>(m_pendingLength));
        m_haveLength = false;
        m_pendingLength = 0;
        emit frameReceived(jpeg);
    }
}
