#include "linkprofile.h"

#include <QtGlobal>
#include <QThread>

static double randomUnit()
{
    return qrand() / static_cast<double>(RAND_MAX);
}

LinkProfile linkProfileFromCode(const QString &code)
{
    const QString k = code.trimmed().toUpper();
    LinkProfile p;
    p.code = k;
    if (k == QLatin1String("P1")) {
        p.rateBps = 50000000;
        p.delayMs = 20.0;
    } else if (k == QLatin1String("P2")) {
        p.rateBps = 5000000;
        p.delayMs = 80.0;
        p.jitterMs = 20.0;
        p.loss = 0.005;
    } else if (k == QLatin1String("P3")) {
        p.rateBps = 1000000;
        p.delayMs = 150.0;
        p.jitterMs = 40.0;
        p.loss = 0.01;
    } else if (k == QLatin1String("P4")) {
        p.rateBps = 256000;
        p.delayMs = 300.0;
        p.jitterMs = 80.0;
        p.loss = 0.03;
    } else if (k == QLatin1String("P5")) {
        // Фон P3 + детерминированный обрыв uplink 15 с (20–35 с).
        p.rateBps = 1000000;
        p.delayMs = 150.0;
        p.jitterMs = 40.0;
        p.loss = 0.01;
        p.outageStartSec = 20.0;
        p.outageEndSec = 35.0;
    } else if (k == QLatin1String("P6")) {
        // Фон P3 + детерминированный обрыв uplink 5 с (20–25 с).
        p.rateBps = 1000000;
        p.delayMs = 150.0;
        p.jitterMs = 40.0;
        p.loss = 0.01;
        p.outageStartSec = 20.0;
        p.outageEndSec = 25.0;
    }
    return p;
}

bool linkProfileActive(const QString &code)
{
    const QString k = code.trimmed().toUpper();
    return k == QLatin1String("P1") || k == QLatin1String("P2") || k == QLatin1String("P3")
           || k == QLatin1String("P4") || k == QLatin1String("P5") || k == QLatin1String("P6");
}

void simulateUplink(const LinkProfile &profile, int payloadBytes)
{
    if (!linkProfileActive(profile.code)) {
        return;
    }
    double seconds = 0.0;
    if (profile.rateBps > 0 && payloadBytes > 0) {
        seconds += (static_cast<double>(payloadBytes) * 8.0) / static_cast<double>(profile.rateBps);
    }
    const double jitter = profile.jitterMs > 0.0
        ? (randomUnit() * 2.0 - 1.0) * profile.jitterMs
        : 0.0;
    seconds += qMax(0.0, (profile.delayMs + jitter) / 1000.0);
    if (seconds > 0.0) {
        QThread::usleep(static_cast<unsigned long>(seconds * 1000000.0));
    }
}

bool simulateMaybeDrop(const LinkProfile &profile, double elapsedSec)
{
    if (profile.outageStartSec >= 0.0 && profile.outageEndSec > profile.outageStartSec) {
        if (elapsedSec >= profile.outageStartSec && elapsedSec < profile.outageEndSec) {
            return true;
        }
    }
    if (profile.loss <= 0.0) {
        return false;
    }
    return randomUnit() < profile.loss;
}
