#pragma once

#include <QObject>
#include <QString>

class QNetworkAccessManager;
class QNetworkReply;

// Checks GitHub releases for a newer version of Goontation.
// Uses the GitHub API to fetch the latest release tag and compares
// it against the running version.
class UpdateChecker : public QObject
{
    Q_OBJECT
public:
    explicit UpdateChecker(QObject *parent = nullptr);

    // Starts an async check. Emits updateAvailable or upToDate.
    void checkForUpdates();

signals:
    void updateAvailable(const QString &version, const QString &url);
    void upToDate();
    void checkFailed(const QString &error);

private:
    void onReplyFinished(QNetworkReply *reply);

    QNetworkAccessManager *m_nam = nullptr;
};