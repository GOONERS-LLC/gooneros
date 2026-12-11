#pragma once

#include "app/AppConfig.h"
#include "app/UpdateChecker.h"
#include "audio/AudioRecorder.h"
#include "asr/Transcriber.h"
#include "platform/Hotkey.h"
#include "platform/TextInserter.h"
#include "ui/MainWindow.h"

#include <QObject>
#include <QSystemTrayIcon>

class QAction;
class QMenu;
class QTimer;

// Ties the whole app together and owns the recording lifecycle:
//
//   Idle -> (hotkey / Record) -> Recording -> (hotkey / Stop)
//       -> Transcribing -> (clipboard paste) -> Idle
//
// All feedback paths are accessible: the status window, tray tooltip,
// notifications and screen-reader announcements.
class AppController : public QObject
{
    Q_OBJECT
public:
    explicit AppController(QObject *parent = nullptr);
    ~AppController() override;

    // Called once main() is ready; loads config, builds the tray,
    // registers the hotkeys and restores the UI state.
    void start();

    // Bring the main window up (used by the tray and by the second
    // instance activation message).
    void showMainWindow();

private:
    enum class State { Idle, Recording, Transcribing };

    void setState(State state);
    void applyHotkey();
    void applyWindowHotkey();
    void applyRepeatHotkey();
    void toggleMainWindow();
    void toggleRecording();
    void togglePause();
    void repeatLast();
    void copyLast();
    void updateTray();
    void updateRecentMenu();
    void updateStats();
    void onRecordingFinished();
    void onRecordingFailed(const QString &error);
    void onSilenceDetected();
    void onTranscriptionProgress(int percent);
    void onTranscriptionFinished(const QString &text);
    void onTranscriptionFailed(const QString &error);
    void onSettingsRequested();
    void onModelsRequested();
    void onCheckUpdatesRequested();
    void onQuitRequested();
    void onExportHistoryRequested();
    void onClearHistoryRequested();
    void onCopySession(const QString &text);
    void onReinsertSession(const QString &text);
    void onElapsedTick();
    QString modelFilePath() const;
    // Battery-saver aware model path (tiny on battery when configured).
    QString effectiveModelFilePath() const;
    static bool isUndoIntent(const QString &text);
    static bool isOnBattery();
    void notify(const QString &title, const QString &body);
    void announceError(const QString &message);
    void announce(const QString &message);
    void announceAlert(const QString &message);
    enum class Sound { Start, Stop, Done, Error };
    void playSound(Sound sound);
    void exportHistory();

    AppConfig m_config;
    HotkeyManager m_hotkey;
    HotkeyManager m_windowHotkey;
    HotkeyManager m_repeatHotkey;
    AudioRecorder m_recorder;
    Transcriber m_transcriber;
    TextInserter m_inserter;
    MainWindow m_window;
    QSystemTrayIcon m_tray;
    QMenu *m_trayMenu = nullptr;
    QMenu *m_recentMenu = nullptr;
    QAction *m_showAction = nullptr;
    QAction *m_recordAction = nullptr;
    QAction *m_pauseAction = nullptr;
    QAction *m_repeatAction = nullptr;
    QAction *m_copyLastAction = nullptr;
    QAction *m_exportAction = nullptr;
    QAction *m_settingsAction = nullptr;
    QAction *m_modelsAction = nullptr;
    QAction *m_autostartAction = nullptr;
    QAction *m_checkUpdatesAction = nullptr;
    QAction *m_quitAction = nullptr;
    UpdateChecker m_updateChecker;
    QTimer *m_elapsedTimer = nullptr;
    State m_state = State::Idle;
    QString m_lastText;
    QStringList m_recent;
    bool m_started = false;
};
