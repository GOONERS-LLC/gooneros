#include "app/AppController.h"

#include "app/Autostart.h"
#include "app/ModelCatalog.h"
#include "app/ModelManager.h"
#include "asr/TextProcessor.h"
#include "speech/Speech.h"
#include "ui/Icons.h"
#include "ui/ModelManagerDialog.h"
#include "ui/SettingsDialog.h"
#include "ui/Theme.h"

#include <QAction>
#include <QApplication>
#include <QAudioDevice>
#include <QClipboard>
#include <QCoreApplication>
#include <QDate>
#include <QDateTime>
#include <QDebug>
#include <QDesktopServices>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMediaDevices>
#include <QMenu>
#include <QMessageBox>
#include <QRegularExpression>
#include <QTextStream>
#include <QTimer>
#include <QUrl>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

namespace {

constexpr int kDebounceMs = 300;
constexpr int kMaxRecent = 5;

QString nowString()
{
    return QDateTime::currentDateTime().toString(QStringLiteral("HH:mm:ss"));
}

} // namespace

AppController::AppController(QObject *parent)
    : QObject(parent)
{
}

AppController::~AppController()
{
    if (m_started) {
        m_config.save();
    }
}

void AppController::start()
{
    m_config = AppConfig::load();
    Autostart::cleanupLegacy();

    // The original app's default lives in its catalog.
    m_config.sanitize();

    // Apply the user's theme and accent color.
    Theme::apply(*qApp, m_config.theme, m_config.accentColor);

    const bool firstRun = !QFileInfo::exists(AppConfig::configPath());

    // --- Window ---
    connect(&m_window, &MainWindow::recordRequested,
            this, &AppController::toggleRecording);
    connect(&m_window, &MainWindow::settingsRequested,
            this, &AppController::onSettingsRequested);
    connect(&m_window, &MainWindow::modelsRequested,
            this, &AppController::onModelsRequested);
    connect(&m_window, &MainWindow::quitRequested,
            this, &AppController::onQuitRequested);
    connect(&m_window, &MainWindow::copySessionRequested,
            this, &AppController::onCopySession);
    connect(&m_window, &MainWindow::reinsertSessionRequested,
            this, &AppController::onReinsertSession);
    connect(&m_window, &MainWindow::clearHistoryRequested,
            this, &AppController::onClearHistoryRequested);
    connect(&m_window, &MainWindow::exportHistoryRequested,
            this, &AppController::onExportHistoryRequested);

    // --- Tray ---
    m_trayMenu = new QMenu;
    m_showAction = m_trayMenu->addAction(QStringLiteral("Show window"));
    m_recordAction = m_trayMenu->addAction(QStringLiteral("Record"));
    m_recordAction->setCheckable(true);
    m_pauseAction = m_trayMenu->addAction(QStringLiteral("Pause"));
    m_pauseAction->setCheckable(true);
    m_pauseAction->setEnabled(false);
    m_trayMenu->addSeparator();
    m_repeatAction = m_trayMenu->addAction(QStringLiteral("Repeat last transcription"));
    m_repeatAction->setEnabled(false);
    m_copyLastAction = m_trayMenu->addAction(QStringLiteral("Copy last transcription"));
    m_copyLastAction->setEnabled(false);
    m_recentMenu = m_trayMenu->addMenu(QStringLiteral("Recent transcriptions"));
    m_recentMenu->setEnabled(false);
    m_trayMenu->addSeparator();
    m_exportAction = m_trayMenu->addAction(QStringLiteral("Export history..."));
    m_settingsAction = m_trayMenu->addAction(QStringLiteral("Settings..."));
    m_modelsAction = m_trayMenu->addAction(QStringLiteral("Models..."));
    m_autostartAction = m_trayMenu->addAction(QStringLiteral("Start at login"));
    m_autostartAction->setCheckable(true);
    m_autostartAction->setChecked(Autostart::isEnabled());
    m_checkUpdatesAction = m_trayMenu->addAction(QStringLiteral("Check for updates..."));
    m_trayMenu->addSeparator();
    m_quitAction = m_trayMenu->addAction(QStringLiteral("Quit"));

    connect(m_showAction, &QAction::triggered,
            this, &AppController::showMainWindow);
    connect(m_recordAction, &QAction::triggered,
            this, &AppController::toggleRecording);
    connect(m_pauseAction, &QAction::triggered,
            this, &AppController::togglePause);
    connect(m_repeatAction, &QAction::triggered,
            this, &AppController::repeatLast);
    connect(m_copyLastAction, &QAction::triggered,
            this, &AppController::copyLast);
    connect(m_exportAction, &QAction::triggered,
            this, &AppController::onExportHistoryRequested);
    connect(m_settingsAction, &QAction::triggered,
            this, &AppController::onSettingsRequested);
    connect(m_modelsAction, &QAction::triggered,
            this, &AppController::onModelsRequested);
    connect(m_autostartAction, &QAction::triggered, this, [this](bool checked) {
        const QString err = Autostart::setEnabled(checked);
        if (!err.isEmpty()) {
            announceError(err);
            m_autostartAction->setChecked(Autostart::isEnabled());
        }
    });
    connect(m_checkUpdatesAction, &QAction::triggered,
            this, &AppController::onCheckUpdatesRequested);
    connect(m_quitAction, &QAction::triggered,
            this, &AppController::onQuitRequested);

    m_tray.setContextMenu(m_trayMenu);
    m_tray.setIcon(Icons::trayIcon(false));
    m_tray.setToolTip(QStringLiteral("Nova Dictation - Idle"));
    connect(&m_tray, &QSystemTrayIcon::activated, this,
            [this](QSystemTrayIcon::ActivationReason reason) {
                if (reason == QSystemTrayIcon::DoubleClick) {
                    showMainWindow();
                }
            });
    connect(&m_tray, &QSystemTrayIcon::messageClicked, this,
            &AppController::showMainWindow);
    m_tray.show();

    // --- Recording / transcription plumbing ---
    connect(&m_hotkey, &HotkeyManager::triggered,
            this, &AppController::toggleRecording);
    connect(&m_repeatHotkey, &HotkeyManager::triggered,
            this, &AppController::repeatLast);
    connect(&m_recorder, &AudioRecorder::finished,
            this, &AppController::onRecordingFinished);
    connect(&m_recorder, &AudioRecorder::failed,
            this, &AppController::onRecordingFailed);
    connect(&m_recorder, &AudioRecorder::levelChanged,
            &m_window, &MainWindow::setVuLevel);
    connect(&m_transcriber, &Transcriber::progress,
            this, &AppController::onTranscriptionProgress);
    connect(&m_transcriber, &Transcriber::finished,
            this, &AppController::onTranscriptionFinished);
    connect(&m_transcriber, &Transcriber::failed,
            this, &AppController::onTranscriptionFailed);
    connect(&m_recorder, &AudioRecorder::silenceDetected,
            this, &AppController::onSilenceDetected);

    // --- Window hotkey (show/hide) ---
    connect(&m_windowHotkey, &HotkeyManager::triggered,
            this, &AppController::toggleMainWindow);

    // --- Recording elapsed timer ---
    m_elapsedTimer = new QTimer(this);
    m_elapsedTimer->setInterval(100);
    connect(m_elapsedTimer, &QTimer::timeout,
            this, &AppController::onElapsedTick);

    m_started = true;
    applyHotkey();
    applyWindowHotkey();
    applyRepeatHotkey();
    setState(State::Idle);
    updateStats();

    // If the configured model is missing, tell the user right away.
    if (modelFilePath().isEmpty()) {
        const ModelEntry *entry = ModelCatalog::find(m_config.model);
        const QString label = entry ? entry->label : m_config.model;
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("Model '%1' is not downloaded yet. "
                              "Open Models... to install it.")
                   .arg(label));
    }

    // First run: show the window so the user sees what they installed.
    if (firstRun) {
        showMainWindow();
    }
}

void AppController::showMainWindow()
{
    m_window.show();
    m_window.raise();
    m_window.activateWindow();
}

void AppController::applyHotkey()
{
    const QString err = m_hotkey.registerHotkey(m_config.hotkey);
    if (!err.isEmpty()) {
        qWarning("%s", qUtf8Printable(err));
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("Global hotkey unavailable: %1. "
                              "Use the Record button or the tray menu instead.")
                   .arg(err));
    }
    m_window.setStatus(
        QStringLiteral("Idle - press %1 to record")
            .arg(err.isEmpty() ? m_config.hotkey : QStringLiteral("Record button")));
}

void AppController::applyWindowHotkey()
{
    const QString err = m_windowHotkey.registerHotkey(m_config.windowHotkey);
    if (!err.isEmpty()) {
        qWarning("%s", qUtf8Printable(err));
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("Window hotkey unavailable: %1. "
                              "Use the tray menu instead.")
                   .arg(err));
    }
}

void AppController::applyRepeatHotkey()
{
    if (m_config.repeatHotkey.trimmed().isEmpty()) {
        m_repeatHotkey.unregisterHotkey();
        return;
    }
    const QString err = m_repeatHotkey.registerHotkey(m_config.repeatHotkey);
    if (!err.isEmpty()) {
        qWarning("%s", qUtf8Printable(err));
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("Repeat hotkey unavailable: %1.").arg(err));
    }
}

void AppController::toggleMainWindow()
{
    if (m_window.isVisible()) {
        m_window.hide();
    } else {
        showMainWindow();
    }
}

void AppController::setState(State state)
{
    m_state = state;
    updateTray();

    switch (state) {
    case State::Idle:
        m_window.setRecordingUi(false);
        m_pauseAction->setEnabled(false);
        m_pauseAction->setChecked(false);
        break;
    case State::Recording:
        m_window.setRecordingUi(true);
        m_window.setStatus(QStringLiteral("Recording..."));
        m_window.setVuLevel(0);
        m_pauseAction->setEnabled(true);
        m_pauseAction->setChecked(false);
        m_elapsedTimer->start();
        if (m_config.hideWindowWhileRecording) {
            m_window.hide();
        }
        break;
    case State::Transcribing:
        m_window.setStatus(QStringLiteral("Transcribing..."));
        m_pauseAction->setEnabled(false);
        m_pauseAction->setChecked(false);
        m_elapsedTimer->stop();
        break;
    }
}

void AppController::updateTray()
{
    switch (m_state) {
    case State::Idle:
        m_tray.setIcon(Icons::trayIcon(false));
        m_tray.setToolTip(QStringLiteral("Nova Dictation - Idle"));
        m_recordAction->setText(QStringLiteral("Record"));
        m_recordAction->setChecked(false);
        break;
    case State::Recording:
        m_tray.setIcon(Icons::trayIcon(true));
        m_tray.setToolTip(QStringLiteral("Nova Dictation - Recording"));
        m_recordAction->setText(QStringLiteral("Stop recording"));
        m_recordAction->setChecked(true);
        break;
    case State::Transcribing:
        m_tray.setIcon(Icons::trayIcon(false));
        m_tray.setToolTip(QStringLiteral("Nova Dictation - Transcribing"));
        m_recordAction->setText(QStringLiteral("Record"));
        m_recordAction->setChecked(false);
        break;
    }
}

void AppController::toggleRecording()
{
    switch (m_state) {
    case State::Idle:
    {
        if (m_recorder.isActive()) {
            m_recorder.stop();
            return;
        }
        QAudioDevice mic;
        for (const QAudioDevice &dev : QMediaDevices::audioInputs()) {
            if (dev.id() == m_config.inputDevice) {
                mic = dev;
                break;
            }
        }
        // Configure VAD if enabled.
        if (m_config.vadEnabled) {
            m_recorder.setVad(m_config.vadThreshold, m_config.vadSilenceMs);
        } else {
            m_recorder.setVad(0, 0);
        }
        m_recorder.setMaxDuration(m_config.maxRecordingSeconds);

        const QString err = m_recorder.start(mic);
        if (!err.isEmpty()) {
            announceError(err);
            notify(QStringLiteral("Nova Dictation"), err);
            return;
        }
        setState(State::Recording);
        playSound(Sound::Start);
        if (m_config.vadEnabled) {
            announce(QStringLiteral("Recording with voice activity detection"));
        } else {
            announce(QStringLiteral("Recording"));
        }
        break;
    }
    case State::Recording:
        m_recorder.stop();
        break;
    case State::Transcribing:
        qInfo("Hotkey pressed while transcribing; ignoring.");
        announce(QStringLiteral("Busy transcribing"));
        break;
    }
}

void AppController::togglePause()
{
    if (m_state != State::Recording) {
        return;
    }
    if (m_recorder.isPaused()) {
        if (m_recorder.resume()) {
            m_pauseAction->setChecked(false);
            m_window.setStatus(QStringLiteral("Recording..."));
            announce(QStringLiteral("Resumed"));
        }
    } else {
        if (m_recorder.pause()) {
            m_pauseAction->setChecked(true);
            m_window.setStatus(QStringLiteral("Paused"));
            announce(QStringLiteral("Paused"));
        }
    }
}

void AppController::repeatLast()
{
    if (m_lastText.trimmed().isEmpty()) {
        announce(QStringLiteral("Nothing to repeat"));
        return;
    }
    QString insertError = m_inserter.insertText(m_lastText);
    if (!insertError.isEmpty()) {
        insertError = m_inserter.typeText(m_lastText);
    }
    if (!insertError.isEmpty()) {
        announceError(insertError);
        return;
    }
    announce(QStringLiteral("Repeated"));
}

void AppController::copyLast()
{
    if (m_lastText.trimmed().isEmpty()) {
        announce(QStringLiteral("Nothing to copy"));
        return;
    }
    QGuiApplication::clipboard()->setText(m_lastText);
    announce(QStringLiteral("Copied to clipboard"));
    m_window.setStatus(QStringLiteral("Copied last transcription to clipboard."));
}

void AppController::updateRecentMenu()
{
    m_recentMenu->clear();
    if (m_recent.isEmpty()) {
        m_recentMenu->setEnabled(false);
        return;
    }
    m_recentMenu->setEnabled(true);
    for (const QString &text : m_recent) {
        const QString oneLine = text.simplified();
        const QString label = oneLine.size() > 60
            ? oneLine.left(57) + QStringLiteral("...")
            : oneLine;
        QAction *action = m_recentMenu->addAction(label);
        action->setToolTip(text);
        connect(action, &QAction::triggered, this, [this, text]() {
            QGuiApplication::clipboard()->setText(text);
            announce(QStringLiteral("Copied to clipboard"));
        });
    }
}

void AppController::updateStats()
{
    // Roll the "today" counters over at midnight.
    const QString today = QDate::currentDate().toString(QStringLiteral("yyyy-MM-dd"));
    if (m_config.statsDate != today) {
        m_config.statsDate = today;
        m_config.statsWordsToday = 0;
        m_config.statsSessionsToday = 0;
    }
    m_window.setStats(
        QStringLiteral("%1 sessions today · %2 words today · %3 sessions · %4 words all time")
            .arg(m_config.statsSessionsToday)
            .arg(m_config.statsWordsToday)
            .arg(m_config.statsSessionsAllTime)
            .arg(m_config.statsWordsAllTime));
}

void AppController::onRecordingFinished()
{
    // Debounce accidental taps of the hotkey.
    if (m_recorder.durationMs() < kDebounceMs) {
        qInfo("Ignoring a %lld ms recording (debounce).",
              static_cast<long long>(m_recorder.durationMs()));
        setState(State::Idle);
        return;
    }

    setState(State::Transcribing);
    playSound(Sound::Stop);
    announce(QStringLiteral("Transcribing"));

    const QByteArray pcm = m_recorder.takeData();
    const QAudioFormat fmt = m_recorder.format();

    // Optionally archive the raw recording as WAV.
    if (m_config.saveRecordingsWav) {
        const QByteArray wav = m_recorder.takeWav();
        if (!wav.isEmpty()) {
            const QString dir = m_config.resolvedWavDir();
            QDir().mkpath(dir);
            const QString file = dir + QLatin1Char('/')
                + QDateTime::currentDateTime().toString(QStringLiteral("yyyy-MM-dd_HH-mm-ss"))
                + QStringLiteral(".wav");
            QFile f(file);
            if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
                f.write(wav);
                qInfo("Saved recording to %s", qUtf8Printable(file));
            } else {
                qWarning("Could not save recording to %s", qUtf8Printable(file));
            }
        }
    }

    // Build a context prompt to guide punctuation and capitalization.
    QString prompt;
    if (m_config.punctuate) {
        prompt = QStringLiteral(
            "Please transcribe with proper punctuation, capitalization, "
            "and sentence structure. Use full sentences with periods, "
            "commas, and capital letters where appropriate.");
    }

    m_transcriber.configure(effectiveModelFilePath(), m_config.language,
                            m_config.beamSize,
                            m_config.device != QStringLiteral("cpu"),
                            prompt, m_config.translateToEnglish);
    m_transcriber.transcribe(pcm, fmt);
}

void AppController::onRecordingFailed(const QString &error)
{
    setState(State::Idle);
    playSound(Sound::Error);
    announceError(error);
    notify(QStringLiteral("Nova Dictation"), error);
}

void AppController::onSilenceDetected()
{
    if (m_state != State::Recording) {
        return;
    }
    qInfo("VAD: silence detected, auto-stopping recording.");
    announce(QStringLiteral("Stopping recording"));
    m_recorder.stop();
}

void AppController::onTranscriptionProgress(int percent)
{
    m_window.setStatus(
        QStringLiteral("Transcribing... %1%").arg(percent));
}

void AppController::onTranscriptionFinished(const QString &text)
{
    setState(State::Idle);
    m_window.setStatus(
        QStringLiteral("Idle - press %1 to record").arg(m_config.hotkey));

    if (text.trimmed().isEmpty()) {
        announceAlert(QStringLiteral("No speech was recognized."));
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("No speech was recognized."));
        // In continuous mode, start listening again.
        if (m_config.continuousMode) {
            QTimer::singleShot(100, this, &AppController::toggleRecording);
        }
        return;
    }

    // Voice undo: "scratch that" undoes the previous insertion instead
    // of inserting anything.
    if (m_config.undoCommands && isUndoIntent(text)) {
        m_inserter.sendUndo();
        announce(QStringLiteral("Undone"));
        m_window.setStatus(QStringLiteral("Previous insertion undone."));
        if (m_config.continuousMode) {
            QTimer::singleShot(100, this, &AppController::toggleRecording);
        }
        return;
    }

    // Post-process: apply text commands, corrections, and capitalization.
    TextProcessor::Options opts;
    opts.commandsEnabled = m_config.textCommands;
    opts.correctionEnabled = m_config.correctionMode;
    opts.emojiEnabled = m_config.emojiCommands;
    opts.dateTimeEnabled = m_config.dateTimeCommands;
    opts.fixDoubledWords = m_config.fixDoubledWords;
    opts.outputFormat = m_config.outputFormat;
    opts.userCommands = m_config.customCommands;
    opts.userReplacements = m_config.customReplacements;
    const QString processedText = TextProcessor::process(text, opts);

    m_window.addSession(nowString(), processedText);
    m_lastText = processedText;
    m_recent.prepend(processedText);
    while (m_recent.size() > kMaxRecent) {
        m_recent.removeLast();
    }
    m_repeatAction->setEnabled(true);
    m_copyLastAction->setEnabled(true);
    updateRecentMenu();

    // Usage statistics.
    const int words = processedText.split(QRegularExpression("\\s+"),
                                          Qt::SkipEmptyParts).size();
    m_config.statsSessionsToday += 1;
    m_config.statsWordsToday += words;
    m_config.statsSessionsAllTime += 1;
    m_config.statsWordsAllTime += words;
    updateStats();

    // Optionally copy the transcription to the clipboard as well.
    if (m_config.copyToClipboard) {
        QGuiApplication::clipboard()->setText(processedText);
    }

    // Insert into the focused application according to the insert mode.
    QString insertError;
    if (m_config.insertMode == QLatin1String("paste")) {
        insertError = m_inserter.insertText(processedText);
    } else if (m_config.insertMode == QLatin1String("type")) {
        insertError = m_inserter.typeText(processedText);
    } else {
        // Automatic: paste, falling back to simulated typing.
        insertError = m_inserter.insertText(processedText);
        if (!insertError.isEmpty()) {
            qWarning("Paste failed (%s); falling back to typing.",
                     qUtf8Printable(insertError));
            insertError = m_inserter.typeText(processedText);
        }
    }
    if (!insertError.isEmpty()) {
        qWarning("Insertion failed: %s", qUtf8Printable(insertError));
        announceAlert(insertError);
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("Could not insert the transcription: %1")
                   .arg(insertError));
        // In continuous mode, start listening again.
        if (m_config.continuousMode) {
            QTimer::singleShot(100, this, &AppController::toggleRecording);
        }
        return;
    }

    playSound(Sound::Done);
    announce(QStringLiteral("Transcription finished"));
    m_tray.setToolTip(QStringLiteral("Nova Dictation - Last: %1")
                          .arg(processedText.simplified().left(60)));
    if (m_config.showNotifications) {
        notify(QStringLiteral("Nova Dictation"),
               QStringLiteral("%1 characters inserted.")
                   .arg(processedText.size()));
    }

    // In continuous mode, automatically start the next recording.
    if (m_config.continuousMode) {
        QTimer::singleShot(100, this, &AppController::toggleRecording);
    }
}

void AppController::onTranscriptionFailed(const QString &error)
{
    setState(State::Idle);
    m_window.setStatus(
        QStringLiteral("Idle - press %1 to record").arg(m_config.hotkey));
    playSound(Sound::Error);
    announceError(error);
    notify(QStringLiteral("Nova Dictation"),
           QStringLiteral("Transcription failed: %1").arg(error));
}

void AppController::onSettingsRequested()
{
    SettingsDialog dialog(&m_config, &m_window);
    connect(&dialog, &SettingsDialog::hotkeyChanged,
            this, [this](const QString &) { applyHotkey(); });
    connect(&dialog, &SettingsDialog::windowHotkeyChanged,
            this, [this](const QString &) { applyWindowHotkey(); });
    connect(&dialog, &SettingsDialog::repeatHotkeyChanged,
            this, [this](const QString &) { applyRepeatHotkey(); });
    connect(&dialog, &SettingsDialog::configChanged,
            this, [this]() {
                QString prompt;
                if (m_config.punctuate) {
                    prompt = QStringLiteral(
                        "Please transcribe with proper punctuation, capitalization, "
                        "and sentence structure. Use full sentences with periods, "
                        "commas, and capital letters where appropriate.");
                }
                m_transcriber.configure(
                    effectiveModelFilePath(), m_config.language, m_config.beamSize,
                    m_config.device != QStringLiteral("cpu"), prompt,
                    m_config.translateToEnglish);
                Theme::apply(*qApp, m_config.theme, m_config.accentColor);
                m_config.save();
            });
    dialog.exec();
}

void AppController::onModelsRequested()
{
    ModelManagerDialog dialog(&m_config, &m_window);
    dialog.exec();
}

void AppController::onCheckUpdatesRequested()
{
    m_checkUpdatesAction->setEnabled(false);
    m_checkUpdatesAction->setText(QStringLiteral("Checking for updates..."));

    connect(&m_updateChecker, &UpdateChecker::updateAvailable,
            this, [this](const QString &version, const QString &url) {
                m_checkUpdatesAction->setEnabled(true);
                m_checkUpdatesAction->setText(QStringLiteral("Check for updates..."));
                const auto answer = QMessageBox::question(
                    &m_window,
                    QStringLiteral("Update available"),
                    QStringLiteral("A newer version of Nova Dictation (%1) is available.\n\n"
                                   "Open the download page?")
                        .arg(version),
                    QMessageBox::Yes | QMessageBox::No);
                if (answer == QMessageBox::Yes) {
                    QDesktopServices::openUrl(QUrl(url));
                }
            });
    connect(&m_updateChecker, &UpdateChecker::upToDate,
            this, [this]() {
                m_checkUpdatesAction->setEnabled(true);
                m_checkUpdatesAction->setText(QStringLiteral("Check for updates..."));
                notify(QStringLiteral("Nova Dictation"),
                       QStringLiteral("You are running the latest version."));
            });
    connect(&m_updateChecker, &UpdateChecker::checkFailed,
            this, [this](const QString &error) {
                m_checkUpdatesAction->setEnabled(true);
                m_checkUpdatesAction->setText(QStringLiteral("Check for updates..."));
                announceError(QStringLiteral("Update check failed: %1").arg(error));
            });

    m_updateChecker.checkForUpdates();
}

void AppController::onQuitRequested()
{
    if (m_config.askBeforeQuit) {
        const auto answer = QMessageBox::question(
            &m_window,
            QStringLiteral("Quit Nova Dictation?"),
            QStringLiteral("Quitting stops the global dictation hotkeys.\n\n"
                           "Quit Nova Dictation?"),
            QMessageBox::Yes | QMessageBox::No);
        if (answer != QMessageBox::Yes) {
            return;
        }
    }
    if (m_state == State::Recording) {
        m_recorder.stop();
    }
    m_config.save();
    qApp->quit();
}

void AppController::onExportHistoryRequested()
{
    exportHistory();
}

void AppController::onClearHistoryRequested()
{
    if (!m_window.hasSessions()) {
        return;
    }
    m_window.clearSessions();
    announce(QStringLiteral("History cleared"));
}

void AppController::onCopySession(const QString &text)
{
    QGuiApplication::clipboard()->setText(text);
    m_window.setStatus(QStringLiteral("Copied to clipboard."));
}

void AppController::onReinsertSession(const QString &text)
{
    QString insertError = m_inserter.insertText(text);
    if (!insertError.isEmpty()) {
        insertError = m_inserter.typeText(text);
    }
    if (!insertError.isEmpty()) {
        announceError(insertError);
        return;
    }
    announce(QStringLiteral("Inserted"));
}

void AppController::onElapsedTick()
{
    if (m_state != State::Recording || m_recorder.isPaused()) {
        return;
    }
    const qint64 ms = m_recorder.durationMs();
    m_window.setStatus(QStringLiteral("Recording... %1 s")
                           .arg(ms / 1000.0, 0, 'f', 1));
}

QString AppController::modelFilePath() const
{
    const ModelEntry *entry = ModelCatalog::find(m_config.model);
    if (!entry) {
        qWarning("Unknown model id in config: %s",
                 qUtf8Printable(m_config.model));
        return {};
    }
    const QString file = ModelCatalog::fileNameForCompute(*entry,
                                                          m_config.computeType);
    const QString path =
        m_config.resolvedModelsDir() + QLatin1Char('/') + file;
    return QFileInfo::exists(path) ? path : QString();
}

QString AppController::effectiveModelFilePath() const
{
    if (!m_config.batterySaverModel || !isOnBattery()) {
        return modelFilePath();
    }
    const ModelEntry *tiny = ModelCatalog::find(QStringLiteral("tiny"));
    if (!tiny) {
        return modelFilePath();
    }
    const QString file = ModelCatalog::fileNameForCompute(*tiny,
                                                          m_config.computeType);
    const QString path =
        m_config.resolvedModelsDir() + QLatin1Char('/') + file;
    if (QFileInfo::exists(path)) {
        qInfo("On battery: using the small model for transcription.");
        return path;
    }
    return modelFilePath();
}

bool AppController::isUndoIntent(const QString &text)
{
    const QString t = text.trimmed().toLower();
    static const QStringList phrases = {
        QStringLiteral("scratch that"),
        QStringLiteral("scratch"),
        QStringLiteral("undo that"),
        QStringLiteral("undo last"),
        QStringLiteral("cancel that"),
        QStringLiteral("delete that"),
    };
    return phrases.contains(t);
}

bool AppController::isOnBattery()
{
#ifdef Q_OS_WIN
    SYSTEM_POWER_STATUS sps;
    if (GetSystemPowerStatus(&sps)) {
        return sps.ACLineStatus == 0; // offline power
    }
    return false;
#else
    return false;
#endif
}

void AppController::notify(const QString &title, const QString &body)
{
    if (m_tray.isVisible()) {
        m_tray.showMessage(title, body, Icons::appIcon(), 5000);
    }
}

void AppController::announceError(const QString &message)
{
    qWarning("%s", qUtf8Printable(message));
    announceAlert(message);
}

void AppController::announce(const QString &message)
{
    if (!m_config.voiceFeedback) {
        return;
    }
    Speech::announce(message);
}

void AppController::announceAlert(const QString &message)
{
    if (!m_config.voiceFeedback) {
        return;
    }
    Speech::announceAlert(message);
}

void AppController::playSound(Sound sound)
{
    if (!m_config.soundEffects) {
        return;
    }
#ifdef Q_OS_WIN
    switch (sound) {
    case Sound::Start:  MessageBeep(0xFFFFFFFF); break;
    case Sound::Stop:   MessageBeep(MB_ICONASTERISK); break;
    case Sound::Done:   MessageBeep(MB_OK); break;
    case Sound::Error:  MessageBeep(MB_ICONERROR); break;
    }
#else
    Q_UNUSED(sound);
    QApplication::beep();
#endif
}

void AppController::exportHistory()
{
    if (!m_window.hasSessions()) {
        announce(QStringLiteral("No history to export"));
        return;
    }
    const QString defaultName = QStringLiteral("novatation-history-")
        + QDateTime::currentDateTime().toString(QStringLiteral("yyyy-MM-dd"));
    const QString path = QFileDialog::getSaveFileName(
        &m_window,
        QStringLiteral("Export session history"),
        QDir::homePath() + QLatin1Char('/') + defaultName,
        QStringLiteral("Text files (*.txt);;Markdown (*.md);;JSON (*.json)"));
    if (path.isEmpty()) {
        return;
    }

    const QVector<QPair<QString, QString>> sessions = m_window.sessions();
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate | QIODevice::Text)) {
        announceError(QStringLiteral("Could not write the export file."));
        return;
    }
    QTextStream out(&f);
    if (path.endsWith(QLatin1String(".json"), Qt::CaseInsensitive)) {
        QJsonArray arr;
        for (const auto &s : sessions) {
            QJsonObject obj;
            obj[QStringLiteral("time")] = s.first;
            obj[QStringLiteral("text")] = s.second;
            arr.append(obj);
        }
        QJsonDocument doc(arr);
        out << doc.toJson(QJsonDocument::Indented);
    } else {
        for (const auto &s : sessions) {
            if (path.endsWith(QLatin1String(".md"), Qt::CaseInsensitive)) {
                out << "## " << s.first << "\n\n" << s.second << "\n\n---\n\n";
            } else {
                out << s.first << "  " << s.second << "\n";
            }
        }
    }
    f.close();
    announce(QStringLiteral("History exported"));
    notify(QStringLiteral("Nova Dictation"),
           QStringLiteral("History exported to %1").arg(path));
}
