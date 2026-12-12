#include "ui/MainWindow.h"

#include "ui/Icons.h"

#include <QClipboard>
#include <QCloseEvent>
#include <QContextMenuEvent>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QLabel>
#include <QListWidget>
#include <QMenu>
#include <QProgressBar>
#include <QPushButton>
#include <QVBoxLayout>

MainWindow::MainWindow(QWidget *parent)
    : QWidget(parent)
{
    setWindowTitle(QStringLiteral("Nova Dictation"));
    setWindowIcon(Icons::appIcon());
    setObjectName(QStringLiteral("mainWindow"));
    setAccessibleName(QStringLiteral("Nova Dictation main window"));
    setMinimumSize(420, 360);
    resize(460, 420);

    auto *title = new QLabel(QStringLiteral("Nova Dictation"), this);
    title->setStyleSheet(QStringLiteral("font-size: 18px; font-weight: bold;"));
    title->setObjectName(QStringLiteral("titleLabel"));

    m_statusLabel = new QLabel(QStringLiteral("Idle"), this);
    m_statusLabel->setObjectName(QStringLiteral("statusLabel"));
    m_statusLabel->setAccessibleName(QStringLiteral("Status"));
    m_statusLabel->setWordWrap(true);

    auto *vuHint = new QLabel(QStringLiteral("Microphone level"), this);
    vuHint->setObjectName(QStringLiteral("mutedLabel"));

    m_vuMeter = new QProgressBar(this);
    m_vuMeter->setObjectName(QStringLiteral("vuMeter"));
    m_vuMeter->setRange(0, 100);
    m_vuMeter->setValue(0);
    m_vuMeter->setTextVisible(false);
    m_vuMeter->setAccessibleName(QStringLiteral("Microphone level"));
    m_vuMeter->setFixedHeight(14);

    auto *historyHint = new QLabel(QStringLiteral("Session history"), this);
    historyHint->setObjectName(QStringLiteral("mutedLabel"));

    m_sessionList = new QListWidget(this);
    m_sessionList->setAccessibleName(QStringLiteral("Session history"));
    m_sessionList->setSelectionMode(QAbstractItemView::SingleSelection);
    m_sessionList->setContextMenuPolicy(Qt::CustomContextMenu);
    m_sessionList->setToolTip(
        QStringLiteral("Double-click a session to copy it; right-click for more."));

    m_statsLabel = new QLabel(this);
    m_statsLabel->setObjectName(QStringLiteral("mutedLabel"));
    m_statsLabel->setAccessibleName(QStringLiteral("Statistics"));

    m_recordButton = new QPushButton(QStringLiteral("Record"), this);
    m_recordButton->setAccessibleName(QStringLiteral("Record"));
    m_recordButton->setIcon(Icons::recordButtonIcon(false));
    m_recordButton->setToolTip(
        QStringLiteral("Toggle recording (same as the global hotkey)."));

    m_settingsButton = new QPushButton(QStringLiteral("Settings..."), this);
    m_settingsButton->setAccessibleName(QStringLiteral("Settings"));

    m_modelsButton = new QPushButton(QStringLiteral("Models..."), this);
    m_modelsButton->setAccessibleName(QStringLiteral("Model manager"));

    m_quitButton = new QPushButton(QStringLiteral("Quit"), this);
    m_quitButton->setAccessibleName(QStringLiteral("Quit"));

    auto *buttonRow = new QHBoxLayout;
    buttonRow->addWidget(m_recordButton);
    buttonRow->addStretch();
    buttonRow->addWidget(m_settingsButton);
    buttonRow->addWidget(m_modelsButton);
    buttonRow->addWidget(m_quitButton);

    auto *layout = new QVBoxLayout(this);
    layout->addWidget(title);
    layout->addWidget(m_statusLabel);
    layout->addSpacing(6);
    layout->addWidget(vuHint);
    layout->addWidget(m_vuMeter);
    layout->addSpacing(10);
    layout->addWidget(historyHint);
    layout->addWidget(m_sessionList, 1);
    layout->addWidget(m_statsLabel);
    layout->addSpacing(8);
    layout->addLayout(buttonRow);

    connect(m_recordButton, &QPushButton::clicked,
            this, &MainWindow::recordRequested);
    connect(m_settingsButton, &QPushButton::clicked,
            this, &MainWindow::settingsRequested);
    connect(m_modelsButton, &QPushButton::clicked,
            this, &MainWindow::modelsRequested);
    connect(m_quitButton, &QPushButton::clicked,
            this, &MainWindow::quitRequested);
    connect(m_sessionList, &QListWidget::itemDoubleClicked,
            this, &MainWindow::onItemDoubleClicked);
    connect(m_sessionList, &QListWidget::customContextMenuRequested,
            this, &MainWindow::onContextMenu);
}

void MainWindow::setStatus(const QString &text)
{
    m_statusLabel->setText(text);
}

void MainWindow::setRecordingUi(bool recording)
{
    m_recording = recording;
    m_recordButton->setText(recording ? QStringLiteral("Stop")
                                      : QStringLiteral("Record"));
    m_recordButton->setIcon(Icons::recordButtonIcon(recording));
    m_recordButton->setAccessibleName(recording ? QStringLiteral("Stop")
                                                : QStringLiteral("Record"));
}

void MainWindow::setVuLevel(qreal level01)
{
    m_vuMeter->setValue(qBound(0, static_cast<int>(level01 * 100.0), 100));
}

void MainWindow::addSession(const QString &timestamp, const QString &fullText)
{
    const QString oneLine = fullText.simplified();
    const QString text = oneLine.size() > 90
        ? oneLine.left(87) + QStringLiteral("...")
        : oneLine;
    auto *item = new QListWidgetItem(QStringLiteral("%1  %2").arg(timestamp, text));
    item->setData(Qt::UserRole, fullText);
    item->setData(Qt::UserRole + 1, timestamp);
    item->setToolTip(fullText);
    m_sessionList->insertItem(0, item);
    m_sessionList->setCurrentRow(0);
}

void MainWindow::clearSessions()
{
    m_sessionList->clear();
}

bool MainWindow::hasSessions() const
{
    return m_sessionList->count() > 0;
}

QVector<QPair<QString, QString>> MainWindow::sessions() const
{
    QVector<QPair<QString, QString>> out;
    out.reserve(m_sessionList->count());
    for (int i = 0; i < m_sessionList->count(); ++i) {
        const QListWidgetItem *item = m_sessionList->item(i);
        out.append({ item->data(Qt::UserRole + 1).toString(),
                     item->data(Qt::UserRole).toString() });
    }
    return out;
}

QString MainWindow::lastSessionText() const
{
    const QListWidgetItem *item = m_sessionList->item(0);
    return item ? item->data(Qt::UserRole).toString() : QString();
}

void MainWindow::setStats(const QString &text)
{
    m_statsLabel->setText(text);
}

void MainWindow::onItemDoubleClicked(QListWidgetItem *item)
{
    if (!item) {
        return;
    }
    const QString text = item->data(Qt::UserRole).toString();
    QGuiApplication::clipboard()->setText(text);
    m_statusLabel->setText(QStringLiteral("Copied to clipboard."));
}

void MainWindow::onContextMenu(const QPoint &pos)
{
    const QListWidgetItem *item = m_sessionList->itemAt(pos);
    QMenu menu(this);
    if (item) {
        const QString text = item->data(Qt::UserRole).toString();
        QAction *copy = menu.addAction(QStringLiteral("Copy"));
        QAction *insert = menu.addAction(QStringLiteral("Insert again"));
        QAction *chosen = menu.exec(m_sessionList->viewport()->mapToGlobal(pos));
        if (chosen == copy) {
            QGuiApplication::clipboard()->setText(text);
            m_statusLabel->setText(QStringLiteral("Copied to clipboard."));
        } else if (chosen == insert) {
            emit reinsertSessionRequested(text);
        }
        return;
    }
    QAction *exportAll = menu.addAction(QStringLiteral("Export history..."));
    QAction *clearAll = menu.addAction(QStringLiteral("Clear history"));
    QAction *chosen = menu.exec(m_sessionList->viewport()->mapToGlobal(pos));
    if (chosen == exportAll) {
        emit exportHistoryRequested();
    } else if (chosen == clearAll) {
        emit clearHistoryRequested();
    }
}

void MainWindow::closeEvent(QCloseEvent *event)
{
    // The app lives in the tray; closing hides the window instead of
    // quitting. The tray menu has a real Quit action.
    event->ignore();
    hide();
}
