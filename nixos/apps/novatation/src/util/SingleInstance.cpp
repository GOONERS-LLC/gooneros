#include "util/SingleInstance.h"

#include <QLocalServer>
#include <QLocalSocket>
#include <QDebug>

namespace {
const char kShowCommand[] = "show";
}

SingleInstance::SingleInstance(QObject *parent)
    : QObject(parent)
{
}

bool SingleInstance::tryAcquire(const QString &name)
{
    // Probe first: if somebody already owns the name, hand over to it.
    QLocalSocket probe;
    probe.connectToServer(name);
    if (probe.waitForConnected(250)) {
        probe.write(kShowCommand, sizeof(kShowCommand) - 1);
        probe.flush();
        probe.waitForBytesWritten(250);
        probe.disconnectFromServer();
        qInfo("Another Nova Dictation instance is running; activating it.");
        return false;
    }

    // A crashed previous instance can leave a stale socket behind.
    QLocalServer::removeServer(name);

    m_server = new QLocalServer(this);
    if (!m_server->listen(name)) {
        // Failed to listen: either the name is owned (we lost the race)
        // or a transient error. Treat it as a non-fatal failure and let
        // the app continue single-process.
        qWarning("Single instance socket listen failed: %s",
                 qUtf8Printable(m_server->errorString()));
    }

    m_primary = true;
    connect(m_server, &QLocalServer::newConnection,
            this, &SingleInstance::onNewConnection);
    qInfo("Single instance established.");
    return true;
}

void SingleInstance::onNewConnection()
{
    while (QLocalSocket *socket = m_server->nextPendingConnection()) {
        connect(socket, &QLocalSocket::disconnected, socket, &QObject::deleteLater);
        connect(socket, &QLocalSocket::readyRead, this, [this, socket]() {
            readCommand(socket);
        });
    }
}

void SingleInstance::readCommand(QLocalSocket *socket)
{
    const QByteArray data = socket->readAll();
    if (data.contains(kShowCommand)) {
        emit activated();
    }
}
