#pragma once

#include <QObject>
#include <QString>

class QThread;
class ModelDownloaderWorker;

// Downloads a model (a small set of files, typically one) from Hugging
// Face into <models>/<id>.downloading, then atomically renames it into
// place. Runs in its own thread; reports progress and completion via
// signals. Mirrors the original download behaviour, including the
// essential-file verification and the temp-directory cleanup.
class ModelDownloader : public QObject
{
    Q_OBJECT
public:
    ModelDownloader(QString modelId, QString repoId, QStringList files,
                    QString destDir, QString userAgent);
    ~ModelDownloader() override;

public slots:
    void start();

signals:
    void progress(int percent, const QString &status);
    void finishedOk(const QString &modelPath);
    void failed(const QString &error);

private:
    QString m_modelId;
    QString m_repoId;
    QStringList m_files;
    QString m_destDir;
    QString m_userAgent;
    ModelDownloaderWorker *m_worker = nullptr;
    QThread *m_thread = nullptr;
};
