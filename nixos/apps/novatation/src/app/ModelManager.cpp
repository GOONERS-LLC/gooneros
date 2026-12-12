#include "app/ModelManager.h"

#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QThread>

namespace {

constexpr qint64 kDownloadChunk = 1024 * 1024;

QString hfUrl(const QString &repoId, const QString &filename)
{
    return QStringLiteral("https://huggingface.co/%1/resolve/main/%2")
        .arg(repoId, filename);
}

} // namespace

class ModelDownloaderWorker : public QObject
{
    Q_OBJECT
public:
    ModelDownloaderWorker(const QString &modelId, const QString &repoId,
                          const QStringList &files, const QString &destDir,
                          const QString &userAgent)
        : m_modelId(modelId), m_repoId(repoId), m_files(files),
          m_destDir(destDir), m_userAgent(userAgent) {}

public slots:
    void run()
    {
        // Models are installed as a single flat file directly in the models
        // directory (e.g. <modelsDir>/ggml-distil-large-v3.bin). Every
        // consumer (modelFilePath(), battery saver, and the Model Manager's
        // status/remove logic) looks there, so download straight to that
        // location using a sibling ".downloading" temp file for atomicity.
        QNetworkAccessManager net;
        QDir().mkpath(m_destDir);

        const int total = m_files.size();
        for (int i = 0; i < total; ++i) {
            const QString filename = m_files.at(i);
            const QString url = hfUrl(m_repoId, filename);
            const QString outPath = m_destDir + QLatin1Char('/') + filename;
            const QString tmpPath = outPath + QStringLiteral(".downloading");

            QFile::remove(tmpPath);
            if (!downloadFile(net, url, tmpPath, filename, i, total)) {
                QFile::remove(tmpPath);
                return;
            }

            // Ensure the essential model file is present and non-trivial.
            const QFileInfo info(tmpPath);
            if (!info.exists() || info.size() < 1024 * 1024) {
                QFile::remove(tmpPath);
                emit failed(QStringLiteral("Download for '%1' is incomplete - model file missing.")
                                .arg(m_modelId));
                return;
            }

            if (!QFile::rename(tmpPath, outPath)) {
                QFile::remove(tmpPath);
                emit failed(QStringLiteral("Could not finalize download for '%1'.")
                                .arg(filename));
                return;
            }
        }

        emit progress(99, QStringLiteral("Finalizing"));
        qInfo("Model '%s' downloaded to %s", qUtf8Printable(m_modelId),
              qUtf8Printable(m_destDir));
        emit finishedOk(m_destDir + QLatin1Char('/') + m_files.first());
    }

signals:
    void progress(int percent, const QString &status);
    void finishedOk(const QString &modelPath);
    void failed(const QString &error);

private:
    bool downloadFile(QNetworkAccessManager &net, const QString &url,
                      const QString &outPath, const QString &filename,
                      int index, int total)
    {
        QNetworkRequest req{QUrl(url)};
        req.setHeader(QNetworkRequest::UserAgentHeader, m_userAgent);
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute,
                         QNetworkRequest::NoLessSafeRedirectPolicy);

        QScopedPointer<QNetworkReply> reply(net.get(req));
        QFile out(outPath);
        if (!out.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            emit failed(QStringLiteral("Could not write download to ") + outPath);
            return false;
        }

        const qint64 fileSize =
            reply->header(QNetworkRequest::ContentLengthHeader).toLongLong();
        qint64 downloaded = 0;

        // Stream the body as it arrives; a 3 GB model must not be buffered.
        QObject::connect(reply.data(), &QNetworkReply::readyRead, [&]() {
            const QByteArray chunk = reply->read(kDownloadChunk);
            out.write(chunk);
            downloaded += chunk.size();
            if (fileSize > 0) {
                const int filePct = int((downloaded * 100.0) / fileSize);
                const int overallPct = int((index + filePct / 100.0) / total * 100.0);
                emit progress(overallPct,
                              QStringLiteral("Downloading %1 (%2%)")
                                  .arg(filename).arg(filePct));
            }
        });

        // Spin the event loop until the reply finishes (we are on a
        // dedicated worker thread, so this cannot block the UI).
        QEventLoop loop;
        QObject::connect(reply.data(), &QNetworkReply::finished, &loop, &QEventLoop::quit);
        loop.exec();

        if (reply->error() != QNetworkReply::NoError) {
            out.close();
            out.remove();
            emit failed(QStringLiteral("HTTP error downloading '%1' for model '%2': %3")
                            .arg(filename, m_modelId, reply->errorString()));
            return false;
        }

        // Drain whatever the last readyRead left behind.
        const QByteArray rest = reply->readAll();
        out.write(rest);
        downloaded += rest.size();
        out.close();

        qInfo("Downloaded %s (%lld bytes)", qUtf8Printable(filename),
              static_cast<long long>(downloaded));
        return true;
    }

    QString m_modelId;
    QString m_repoId;
    QStringList m_files;
    QString m_destDir;
    QString m_userAgent;
};

ModelDownloader::ModelDownloader(QString modelId, QString repoId, QStringList files,
                                 QString destDir, QString userAgent)
    : m_modelId(std::move(modelId)), m_repoId(std::move(repoId)),
      m_files(std::move(files)), m_destDir(std::move(destDir)),
      m_userAgent(std::move(userAgent))
{
    m_thread = new QThread;
    m_worker = new ModelDownloaderWorker(m_modelId, m_repoId, m_files, m_destDir, m_userAgent);
    m_worker->moveToThread(m_thread);

    connect(m_thread, &QThread::started, m_worker, &ModelDownloaderWorker::run);
    connect(m_worker, &ModelDownloaderWorker::progress, this, &ModelDownloader::progress);
    connect(m_worker, &ModelDownloaderWorker::finishedOk, this, &ModelDownloader::finishedOk);
    connect(m_worker, &ModelDownloaderWorker::failed, this, &ModelDownloader::failed);
    connect(m_worker, &ModelDownloaderWorker::finishedOk, m_thread, &QThread::quit);
    connect(m_worker, &ModelDownloaderWorker::failed, m_thread, &QThread::quit);
    connect(m_thread, &QThread::finished, m_worker, &QObject::deleteLater);
    connect(m_thread, &QThread::finished, m_thread, &QThread::deleteLater);
}

void ModelDownloader::start()
{
    m_thread->start();
}

ModelDownloader::~ModelDownloader()
{
    m_thread->quit();
    m_thread->wait(5000);
}

#include "ModelManager.moc"

