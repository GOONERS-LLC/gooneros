#include "ui/ModelManagerDialog.h"

#include "app/AppConfig.h"
#include "app/ModelCatalog.h"
#include "app/ModelManager.h"

#include <QFile>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QLabel>
#include <QListWidget>
#include <QMessageBox>
#include <QProgressBar>
#include <QPushButton>
#include <QThread>
#include <QVBoxLayout>

namespace {

QString humanSize(qint64 bytes)
{
    const QStringList units = { QStringLiteral("B"), QStringLiteral("KB"),
                                QStringLiteral("MB"), QStringLiteral("GB"),
                                QStringLiteral("TB") };
    double size = bytes;
    int unit = 0;
    while (size >= 1024.0 && unit < units.size() - 1) {
        size /= 1024.0;
        ++unit;
    }
    return QStringLiteral("%1 %2").arg(size, 0, 'f', unit == 0 ? 0 : 1)
        .arg(units.at(unit));
}

// Computes the display line for every model. Runs off the UI thread so a
// slow models directory never hangs the dialog on open.
class RefreshWorker : public QObject
{
    Q_OBJECT
public:
    RefreshWorker(QString modelsDir, QString computeType,
                  QVector<StatusRow> *out)
        : m_modelsDir(std::move(modelsDir))
        , m_computeType(std::move(computeType))
        , m_out(out)
    {
    }

public slots:
    void run()
    {
        const QString dir = m_modelsDir + QLatin1Char('/');
        for (const ModelEntry &entry : ModelCatalog::all()) {
            const QString file = ModelCatalog::fileNameForCompute(entry,
                                                                  m_computeType);
            const QFileInfo info(dir + file);
            QString text;
            if (info.exists()) {
                text = QStringLiteral("%1 - %2  [installed %3]")
                    .arg(entry.label, entry.sizeText, humanSize(info.size()));
            } else {
                text = QStringLiteral("%1 - %2  [not downloaded]")
                    .arg(entry.label, entry.sizeText);
            }
            m_out->append({ entry.id, text, entry.description });
        }
        emit done();
    }

signals:
    void done();

private:
    QString m_modelsDir;
    QString m_computeType;
    QVector<StatusRow> *m_out;
};

} // namespace

ModelManagerDialog::ModelManagerDialog(AppConfig *config, QWidget *parent)
    : QDialog(parent)
    , m_config(config)
{
    setWindowTitle(QStringLiteral("Model Manager - Nova Dictation"));
    setAccessibleName(QStringLiteral("Model manager"));
    setMinimumSize(520, 360);
    resize(560, 400);

    m_list = new QListWidget(this);
    m_list->setAccessibleName(QStringLiteral("Available models"));

    m_statusLabel = new QLabel(this);
    m_statusLabel->setObjectName(QStringLiteral("statusLabel"));
    m_statusLabel->setWordWrap(true);
    m_statusLabel->setAccessibleName(QStringLiteral("Status"));

    m_progressBar = new QProgressBar(this);
    m_progressBar->setRange(0, 100);
    m_progressBar->setValue(0);
    m_progressBar->setTextVisible(false);
    m_progressBar->setVisible(false);

    m_downloadButton = new QPushButton(QStringLiteral("Download"), this);
    m_removeButton = new QPushButton(QStringLiteral("Remove"), this);
    auto *closeButton = new QPushButton(QStringLiteral("Close"), this);

    auto *buttonRow = new QHBoxLayout;
    buttonRow->addWidget(m_downloadButton);
    buttonRow->addWidget(m_removeButton);
    buttonRow->addStretch();
    buttonRow->addWidget(closeButton);

    auto *layout = new QVBoxLayout(this);
    layout->addWidget(new QLabel(
        QStringLiteral("Models are downloaded from Hugging Face. "
                       "Downloads continue in the background if you close this window."), this));
    layout->addWidget(m_list, 1);
    layout->addWidget(m_progressBar);
    layout->addWidget(m_statusLabel);
    layout->addLayout(buttonRow);

    connect(m_downloadButton, &QPushButton::clicked,
            this, &ModelManagerDialog::startDownload);
    connect(m_removeButton, &QPushButton::clicked,
            this, &ModelManagerDialog::removeSelected);
    connect(closeButton, &QPushButton::clicked, this, &QDialog::accept);

    refreshList();
}

ModelManagerDialog::~ModelManagerDialog()
{
    if (m_refreshThread && m_refreshThread->isRunning()) {
        m_refreshThread->quit();
        m_refreshThread->wait(3000);
    }
}

void ModelManagerDialog::refreshList()
{
    // Only one refresh at a time; the worker hands off results to the UI
    // thread, so a slow disk cannot stall the dialog.
    if (m_refreshThread && m_refreshThread->isRunning()) {
        return;
    }

    m_pending.clear();
    m_refreshThread = new QThread(this);
    auto *worker = new RefreshWorker(m_config->resolvedModelsDir(),
                                     m_config->computeType, &m_pending);
    worker->moveToThread(m_refreshThread);

    connect(m_refreshThread, &QThread::started, worker, &RefreshWorker::run);
    connect(worker, &RefreshWorker::done,
            this, &ModelManagerDialog::applyRefresh);
    connect(m_refreshThread, &QThread::finished,
            worker, &QObject::deleteLater);
    connect(worker, &QObject::destroyed,
            m_refreshThread, &QObject::deleteLater);

    m_refreshThread->start();
}

void ModelManagerDialog::applyRefresh()
{
    // Repopulating the list must never re-trigger selection signals,
    // otherwise clear()/setCurrentRow() cascade into re-entrant calls.
    const QSignalBlocker blocker(m_list);
    const int current = m_list->currentRow();
    m_list->clear();
    for (int i = 0; i < m_pending.size(); ++i) {
        const StatusRow &row = m_pending.at(i);
        auto *item = new QListWidgetItem(row.text, m_list);
        item->setData(Qt::UserRole, row.id);
        item->setToolTip(row.tooltip);
    }
    if (current >= 0 && current < m_list->count()) {
        m_list->setCurrentRow(current);
    }
    if (m_refreshThread) {
        m_refreshThread->quit();
        // The thread is freed via the worker-destroyed->deleteLater chain
        // once it stops; clear the pointer so the destructor never touches
        // a freed QThread.
        m_refreshThread = nullptr;
    }
}

void ModelManagerDialog::startDownload()
{
    QListWidgetItem *item = m_list->currentItem();
    if (!item) {
        m_statusLabel->setText(QStringLiteral("Select a model first."));
        return;
    }
    const QString id = item->data(Qt::UserRole).toString();
    const ModelEntry *entry = ModelCatalog::find(id);
    if (!entry) {
        return;
    }

    const QString file = ModelCatalog::fileNameForCompute(*entry,
                                                          m_config->computeType);
    const QString path =
        m_config->resolvedModelsDir() + QLatin1Char('/') + file;
    if (QFileInfo::exists(path)) {
        m_statusLabel->setText(
            QStringLiteral("%1 is already installed.").arg(entry->label));
        return;
    }

    auto *dl = new ModelDownloader(entry->id, entry->repoId, { file },
                                   m_config->resolvedModelsDir(),
                                   ModelCatalog::userAgent());
    m_activeDownloads.append(dl);
    m_progressBar->setVisible(true);
    m_progressBar->setValue(0);
    m_statusLabel->setText(
        QStringLiteral("Downloading %1...").arg(entry->label));

    connect(dl, &ModelDownloader::progress,
            this, &ModelManagerDialog::onProgress);
    connect(dl, &ModelDownloader::finishedOk,
            this, &ModelManagerDialog::onDownloadFinished);
    connect(dl, &ModelDownloader::failed,
            this, &ModelManagerDialog::onDownloadFailed);

    dl->start();
}

void ModelManagerDialog::removeSelected()
{
    QListWidgetItem *item = m_list->currentItem();
    if (!item) {
        return;
    }
    const QString id = item->data(Qt::UserRole).toString();
    const ModelEntry *entry = ModelCatalog::find(id);
    if (!entry) {
        return;
    }
    const QString file = ModelCatalog::fileNameForCompute(*entry,
                                                          m_config->computeType);
    const QString path =
        m_config->resolvedModelsDir() + QLatin1Char('/') + file;

    if (!QFileInfo::exists(path)) {
        m_statusLabel->setText(
            QStringLiteral("%1 is not installed.").arg(entry->label));
        return;
    }

    const auto answer = QMessageBox::question(
        this, QStringLiteral("Remove model"),
        QStringLiteral("Remove %1?\nThis deletes the model file from disk.")
            .arg(entry->label));
    if (answer != QMessageBox::Yes) {
        return;
    }

    if (QFile::remove(path)) {
        m_statusLabel->setText(
            QStringLiteral("%1 removed.").arg(entry->label));
    } else {
        m_statusLabel->setText(
            QStringLiteral("Could not remove %1.").arg(entry->label));
    }
    refreshList();
}

void ModelManagerDialog::onProgress(int percent, const QString &status)
{
    m_progressBar->setValue(percent);
    if (!status.isEmpty()) {
        m_statusLabel->setText(status);
    }
}

void ModelManagerDialog::onDownloadFinished(const QString &modelPath)
{
    m_progressBar->setVisible(false);
    m_statusLabel->setText(
        QStringLiteral("Download complete: %1")
            .arg(QFileInfo(modelPath).fileName()));
    refreshList();
    if (auto *dl = qobject_cast<ModelDownloader *>(sender())) {
        m_activeDownloads.removeAll(dl);
        dl->deleteLater();
    }
}

void ModelManagerDialog::onDownloadFailed(const QString &error)
{
    m_progressBar->setVisible(false);
    m_statusLabel->setText(QStringLiteral("Download failed: %1").arg(error));
    refreshList();
    if (auto *dl = qobject_cast<ModelDownloader *>(sender())) {
        m_activeDownloads.removeAll(dl);
        dl->deleteLater();
    }
}

#include "ui/ModelManagerDialog.moc"
