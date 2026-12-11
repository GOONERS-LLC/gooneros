#pragma once

#include <QObject>

class QLocalServer;
class QLocalSocket;

// Ensures only one instance of Goontation runs. The first process wins
// and listens on a local socket; later launches connect, poke it with a
// "show" command and exit.
class SingleInstance : public QObject
{
    Q_OBJECT
public:
    explicit SingleInstance(QObject *parent = nullptr);

    // Returns true if this process is the primary instance. On failure
    // (best-effort, e.g. a stale socket) the app is allowed to continue.
    bool tryAcquire(const QString &name);

signals:
    // Emitted when a secondary instance asks the primary to show itself.
    void activated();

private:
    void onNewConnection();
    void readCommand(QLocalSocket *socket);

    QLocalServer *m_server = nullptr;
    bool m_primary = false;
};
