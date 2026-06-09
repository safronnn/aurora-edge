#ifndef LINKPROFILE_H
#define LINKPROFILE_H

#include <QString>

struct LinkProfile {
    QString code;
    int rateBps = 0;
    double delayMs = 0.0;
    double jitterMs = 0.0;
    double loss = 0.0;
    // Окно полного обрыва uplink (с), относительно начала измерения; <0 — выключено.
    double outageStartSec = -1.0;
    double outageEndSec = -1.0;
};

LinkProfile linkProfileFromCode(const QString &code);
bool linkProfileActive(const QString &code);
void simulateUplink(const LinkProfile &profile, int payloadBytes);
bool simulateMaybeDrop(const LinkProfile &profile, double elapsedSec = 0.0);

#endif // LINKPROFILE_H
