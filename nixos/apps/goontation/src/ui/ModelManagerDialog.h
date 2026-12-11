#pragma once

#include <QDialog>
#include <QList>
#include <QString>
#include <QVector>

class QLabel;
class QListWidget;
class QProgressBar;
class QPushButton;
class QThread;
class AppConfig;
class ModelDownloader;

struct StatusRow
{
    QString id;
    QString text;
    QString tooltip;
};

// Lists every model in the catalog with its current status (not
// downloaded / downloading with progress / installed with size) and
// allows downloading and removing them. Downloads stream to disk in the
// background and can run while the dialog is closed. The status list is
// computed on a background thread so that opening the dialog never
// blocks the UI on slow filesystem access.
class ModelManagerDialog : public QDialog
{
    Q_OBJECT
public:
    explicit ModelManagerDialog(AppConfig *config, QWidget *parent = nullptr);
    ~ModelManagerDialog() override;

private:
    void refreshList();
    void startDownload();
    void removeSelected();
    void onProgress(int percent, const QString &status);
    void onDownloadFinished(const QString &modelPath);
    void onDownloadFailed(const QString &error);
    void applyRefresh();

    AppConfig *m_config;
    QListWidget *m_list = nullptr;
    QLabel *m_statusLabel = nullptr;
    QProgressBar *m_progressBar = nullptr;
    QPushButton *m_downloadButton = nullptr;
    QPushButton *m_removeButton = nullptr;
    QList<ModelDownloader *> m_activeDownloads;
    QVector<StatusRow> m_pending;
    QThread *m_refreshThread = nullptr;
};
