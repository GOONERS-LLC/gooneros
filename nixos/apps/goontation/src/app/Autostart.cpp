#include "app/Autostart.h"

#include <QCoreApplication>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QSettings>
#include <QStandardPaths>
#include <QTextStream>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

namespace {

#ifdef Q_OS_WIN
const QString kRunKey = QStringLiteral(
    "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run");
const QString kValueName = QStringLiteral("Goontation");
const QString kLegacyValueName = QStringLiteral("Whisperpad");

bool removeLegacyValue()
{
    QSettings settings(kRunKey, QSettings::NativeFormat);
    if (!settings.contains(kLegacyValueName)) {
        return false;
    }
    settings.remove(kLegacyValueName);
    settings.sync();
    return true;
}
#else
const QString kAutostartFile() {
    return QStandardPaths::writableLocation(QStandardPaths::ConfigLocation)
        + QStringLiteral("/autostart/goontation.desktop");
}
#endif

} // namespace

namespace Autostart {

QString launchCommand()
{
#ifdef Q_OS_WIN
    // Windows Run values use a single string with the path quoted.
    return QStringLiteral("\"%1\"").arg(QCoreApplication::applicationFilePath());
#else
    return QCoreApplication::applicationFilePath();
#endif
}

#ifdef Q_OS_WIN

bool isEnabled()
{
    QSettings settings(kRunKey, QSettings::NativeFormat);
    return settings.value(kValueName).toString() == launchCommand();
}

QString setEnabled(bool enable)
{
    // Always clean up the old app's entry when toggling.
    if (removeLegacyValue()) {
        qInfo("Removed legacy Whisperpad autostart entry.");
    }

    QSettings settings(kRunKey, QSettings::NativeFormat);
    if (enable) {
        settings.setValue(kValueName, launchCommand());
        settings.sync();
        if (settings.status() != QSettings::NoError) {
            return QStringLiteral("Could not write to the registry.");
        }
        qInfo("Autostart enabled.");
    } else {
        settings.remove(kValueName);
        settings.sync();
        if (settings.status() != QSettings::NoError) {
            return QStringLiteral("Could not update the registry.");
        }
        qInfo("Autostart disabled.");
    }
    return {};
}

void cleanupLegacy()
{
    removeLegacyValue();
}

#else // Q_OS_UNIX

bool isEnabled()
{
    return QFile::exists(kAutostartFile());
}

QString setEnabled(bool enable)
{
    const QString path = kAutostartFile();
    if (!enable) {
        if (QFile::remove(path)) {
            qInfo("Autostart disabled.");
        }
        return {};
    }

    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate | QIODevice::Text)) {
        return QStringLiteral("Could not write the autostart entry.");
    }
    QTextStream out(&f);
    out << "[Desktop Entry]\n"
        << "Type=Application\n"
        << "Name=Nova Dictation\n"
        << "Comment=Global dictation hotkey\n"
        << "Exec=" << launchCommand() << "\n"
        << "X-GNOME-Autostart-enabled=true\n";
    f.close();
    qInfo("Autostart enabled.");
    return {};
}

void cleanupLegacy()
{
    const QString legacy = QStandardPaths::writableLocation(
                               QStandardPaths::ConfigLocation)
        + QStringLiteral("/autostart/whisperpad.desktop");
    if (QFile::remove(legacy)) {
        qInfo("Removed legacy whisperpad.desktop autostart entry.");
    }
}

#endif

} // namespace Autostart
