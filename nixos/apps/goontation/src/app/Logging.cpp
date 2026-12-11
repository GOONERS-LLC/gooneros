#include "app/Logging.h"

#include <QDateTime>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QMutex>
#include <QMutexLocker>
#include <QTextStream>
#include <cstdio>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

namespace Logging {

namespace {

QFile *g_logFile = nullptr;
QMutex g_mutex;

void handler(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    QMutexLocker lock(&g_mutex);

    const QString level = [type]() {
        switch (type) {
        case QtDebugMsg:    return QStringLiteral("DEBUG");
        case QtInfoMsg:     return QStringLiteral("INFO");
        case QtWarningMsg:  return QStringLiteral("WARN");
        case QtCriticalMsg: return QStringLiteral("ERROR");
        case QtFatalMsg:    return QStringLiteral("CRITICAL");
        }
        return QStringLiteral("?");
    }();

    const QString line = QStringLiteral("[%1] %2: %3")
        .arg(QDateTime::currentDateTime().toString(QStringLiteral("HH:mm:ss")),
             level, msg);

    if (g_logFile) {
        QTextStream out(g_logFile);
        out << line << Qt::endl;
        out.flush();
    }
    fprintf(stderr, "%s\n", qUtf8Printable(line));
    fflush(stderr);

    if (type == QtFatalMsg) {
        abort();
    }
}

} // namespace

void setup(const QString &logsDir, bool console)
{
    if (console) {
#ifdef Q_OS_WIN
        // Give a GUI-subsystem build a real console when requested.
        if (!AttachConsole(ATTACH_PARENT_PROCESS)) {
            AllocConsole();
        }
        FILE *out = nullptr;
        FILE *err = nullptr;
        freopen_s(&out, "CONOUT$", "w", stdout);
        freopen_s(&err, "CONOUT$", "w", stderr);
#endif
    }

    QDir().mkpath(logsDir);
    g_logFile = new QFile(logsDir + QStringLiteral("/app.log"));
    if (g_logFile->open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
        qInstallMessageHandler(handler);
        qInfo("=== Nova Dictation started ===");
    } else {
        delete g_logFile;
        g_logFile = nullptr;
    }
}

} // namespace Logging
