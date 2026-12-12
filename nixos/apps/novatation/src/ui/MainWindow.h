#pragma once

#include <QPair>
#include <QVector>
#include <QWidget>

class QLabel;
class QListWidget;
class QListWidgetItem;
class QProgressBar;
class QPushButton;

// The app's main window: status readout, a live VU meter, the session
// history and the manual controls. It is hidden at launch and lives in
// the tray; closing it hides it again. Everything here is a plain,
// accessible Qt widget so screen readers announce it without extra work.
class MainWindow : public QWidget
{
    Q_OBJECT
public:
    explicit MainWindow(QWidget *parent = nullptr);

    void setStatus(const QString &text);
    void setRecordingUi(bool recording);
    void setVuLevel(qreal level01);
    void addSession(const QString &timestamp, const QString &fullText);
    void clearSessions();
    bool hasSessions() const;
    // All sessions as (timestamp, full text), newest first.
    QVector<QPair<QString, QString>> sessions() const;
    // Latest session text, or empty.
    QString lastSessionText() const;
    void setStats(const QString &text);

signals:
    void recordRequested();
    void settingsRequested();
    void modelsRequested();
    void quitRequested();
    void copySessionRequested(const QString &text);
    void reinsertSessionRequested(const QString &text);
    void clearHistoryRequested();
    void exportHistoryRequested();

protected:
    void closeEvent(QCloseEvent *event) override;

private:
    void onItemDoubleClicked(QListWidgetItem *item);
    void onContextMenu(const QPoint &pos);

    QLabel *m_statusLabel = nullptr;
    QProgressBar *m_vuMeter = nullptr;
    QListWidget *m_sessionList = nullptr;
    QLabel *m_statsLabel = nullptr;
    QPushButton *m_recordButton = nullptr;
    QPushButton *m_settingsButton = nullptr;
    QPushButton *m_modelsButton = nullptr;
    QPushButton *m_quitButton = nullptr;
    bool m_recording = false;
};
