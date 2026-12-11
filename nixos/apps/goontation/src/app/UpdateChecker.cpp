#include "app/UpdateChecker.h"

#include <QCoreApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

namespace {

// GitHub repo where releases are published.
const QUrl kReleasesApi(QStringLiteral(
    "https://api.github.com/repos/aarya/goontation/releases/latest"));

// Simple semantic version comparison: "1.2.3" > "1.2.2".
bool isNewerVersion(const QString &candidate, const QString &current)
{
    const QStringList a = candidate.split(QLatin1Char('.'));
    const QStringList b = current.split(QLatin1Char('.'));
    const int n = qMax(a.size(), b.size());
    for (int i = 0; i < n; ++i) {
        const int av = i < a.size() ? a[i].toInt() : 0;
        const int bv = i < b.size() ? b[i].toInt() : 0;
        if (av != bv) {
            return av > bv;
        }
    }
    return false;
}

} // namespace

UpdateChecker::UpdateChecker(QObject *parent)
    : QObject(parent)
    , m_nam(new QNetworkAccessManager(this))
{
}

void UpdateChecker::checkForUpdates()
{
    QNetworkRequest request(kReleasesApi);
    request.setHeader(QNetworkRequest::UserAgentHeader,
                      QStringLiteral("Goontation/%1")
                          .arg(QCoreApplication::applicationVersion()));
    request.setRawHeader("Accept", "application/vnd.github+json");

    QNetworkReply *reply = m_nam->get(request);
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        onReplyFinished(reply);
    });
}

void UpdateChecker::onReplyFinished(QNetworkReply *reply)
{
    reply->deleteLater();

    if (reply->error() != QNetworkReply::NoError) {
        emit checkFailed(reply->errorString());
        return;
    }

    const QJsonDocument doc = QJsonDocument::fromJson(reply->readAll());
    if (!doc.isObject()) {
        emit checkFailed(QStringLiteral("Invalid response from update server."));
        return;
    }

    const QJsonObject obj = doc.object();
    const QString tag = obj.value(QStringLiteral("tag_name")).toString();
    const QString url = obj.value(QStringLiteral("html_url")).toString();

    // Strip a leading "v" from the tag (e.g. "v1.1.0" -> "1.1.0").
    QString version = tag;
    if (version.startsWith(QLatin1Char('v'), Qt::CaseInsensitive)) {
        version = version.mid(1);
    }

    const QString current = QCoreApplication::applicationVersion();
    if (isNewerVersion(version, current)) {
        emit updateAvailable(version, url);
    } else {
        emit upToDate();
    }
}