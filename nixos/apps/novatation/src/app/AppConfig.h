#pragma once

#include <QJsonObject>
#include <QPair>
#include <QString>
#include <QVector>

// Persistent configuration for Novatation, stored as JSON in the
// per-user application data directory (mirrors the original app's
// settings.json behaviour, including the legacy-directory migration).
class AppConfig
{
public:
    AppConfig() = default;

    QString hotkey = QStringLiteral("ctrl+d");
    QString windowHotkey = QStringLiteral("ctrl+shift+d");
    QString repeatHotkey;                              // empty = disabled
    QString language;
    QString model = QStringLiteral("distil-large-v3");
    QString device = QStringLiteral("auto");       // auto | cpu | cuda
    QString computeType = QStringLiteral("default"); // default|int8|int8_float16|float16|float32
    QString modelsDir;                             // empty = default under app data
    QString inputDevice;                           // empty = system default mic

    int beamSize = 1;      // 1..10
    int maxRetries = 3;    // 1..10
    int sampleRate = 16000;
    int channels = 1;
    int chunkSize = 1024;
    int maxRecordingSeconds = 300; // recording cap, 10..600

    bool showNotifications = true;
    bool copyToClipboard = false;  // also copy transcription to clipboard

    // Voice Activity Detection: auto-start/stop recording based on speech.
    bool vadEnabled = false;
    int vadThreshold = 15;         // 1..100, percentage of peak
    int vadSilenceMs = 1000;       // ms of silence before auto-stop

    // Continuous dictation: after each transcription, immediately start
    // a new recording without requiring another hotkey press.
    bool continuousMode = false;

    // Post-processing: punctuation, capitalization, and text commands.
    bool punctuate = true;         // encourage punctuation/capitalization
    bool textCommands = true;      // process "new paragraph", "delete last word", etc.
    bool correctionMode = true;    // process "correct [word]" commands
    bool emojiCommands = true;     // "smiley face" -> emoji
    bool dateTimeCommands = true;  // "insert date" / "insert time"
    bool undoCommands = true;      // "scratch that" undoes the last insertion
    bool fixDoubledWords = true;   // collapse "the the" -> "the"
    QString outputFormat = QStringLiteral("sentence"); // sentence|title|upper|lower

    // User customization lists (phrase -> replacement text).
    QVector<QPair<QString, QString>> customCommands;     // voice phrase -> text
    QVector<QPair<QString, QString>> customReplacements; // word -> replacement

    // Feedback & behaviour.
    bool voiceFeedback = true;         // screen-reader announcements
    bool soundEffects = true;          // system beeps on start/stop
    bool hideWindowWhileRecording = false;
    bool askBeforeQuit = true;
    QString insertMode = QStringLiteral("auto"); // auto|paste|type

    // Appearance.
    QString theme = QStringLiteral("dark");      // dark|light|amoled|system
    QString accentColor = QStringLiteral("#cba6f7");

    // Power & translation.
    bool batterySaverModel = false;    // use the tiny model on battery
    bool translateToEnglish = false;   // whisper translate=true

    // Recording archive.
    bool saveRecordingsWav = false;    // keep a WAV of every recording
    QString wavDir;                    // empty = <appdata>/recordings

    // Usage statistics.
    QString statsDate;                 // yyyy-MM-dd of the current day bucket
    int statsWordsToday = 0;
    int statsSessionsToday = 0;
    qint64 statsWordsAllTime = 0;
    qint64 statsSessionsAllTime = 0;

    // Where per-user data lives (%APPDATA%/Novatation on Windows,
    // ~/.config/Novatation on Linux). Migrates an existing "Whisperpad"
    // folder across on first run so a rename never costs model downloads.
    static QString appDataDir();
    static QString configPath();
    static QString defaultModelsDir();
    static QString logsDir();
    static QString defaultWavDir();

    QString resolvedModelsDir() const;
    QString resolvedWavDir() const;

    void sanitize();
    static AppConfig load();
    void save() const;
    void toJson(QJsonObject &out) const;
    void fromJson(const QJsonObject &in);

private:
    static void writeStringPairs(const QVector<QPair<QString, QString>> &pairs,
                                 const QString &key, QJsonObject &out);
    static void readStringPairs(QVector<QPair<QString, QString>> &pairs,
                                const QString &key, const QJsonObject &in);
};
