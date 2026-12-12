#include "app/AppConfig.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QStandardPaths>
#include <QDebug>

namespace {

// Old folder name the app previously used; renamed to the new one on
// first launch so models and settings carry over (instant on same volume).
const QString kLegacyAppName = QStringLiteral("Whisperpad");
const QString kAppName = QStringLiteral("Novatation");

QString legacyAppDataDir()
{
    return QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)
            .replace(kAppName, kLegacyAppName, Qt::CaseInsensitive);
}

bool isHexColor(const QString &s)
{
    if (s.size() != 7 || !s.startsWith(QLatin1Char('#'))) {
        return false;
    }
    for (int i = 1; i < s.size(); ++i) {
        const QChar c = s.at(i);
        const bool hex = (c >= QLatin1Char('0') && c <= QLatin1Char('9'))
            || (c >= QLatin1Char('a') && c <= QLatin1Char('f'))
            || (c >= QLatin1Char('A') && c <= QLatin1Char('F'));
        if (!hex) {
            return false;
        }
    }
    return true;
}

} // namespace

QString AppConfig::appDataDir()
{
    const QString dir = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);

    const QDir newDir(dir);
    const QDir legacyDir(legacyAppDataDir());
    if (!newDir.exists() && legacyDir.exists()) {
        QDir parent = newDir;
        parent.cdUp();
        const QString newPath = newDir.absolutePath();
        const QString oldPath = legacyDir.absolutePath();
        if (QFile::rename(oldPath, newPath)) {
            qInfo("Migrated settings and models from %s to %s",
                  qUtf8Printable(oldPath), qUtf8Printable(newPath));
        } else {
            qWarning("Could not move %s to %s; continuing to use the old folder",
                     qUtf8Printable(oldPath), qUtf8Printable(newPath));
            return oldPath;
        }
    }
    QDir().mkpath(dir);
    return dir;
}

QString AppConfig::configPath()
{
    return appDataDir() + QStringLiteral("/settings.json");
}

QString AppConfig::defaultModelsDir()
{
    return appDataDir() + QStringLiteral("/models");
}

QString AppConfig::logsDir()
{
    const QString dir = appDataDir() + QStringLiteral("/logs");
    QDir().mkpath(dir);
    return dir;
}

QString AppConfig::defaultWavDir()
{
    return appDataDir() + QStringLiteral("/recordings");
}

QString AppConfig::resolvedModelsDir() const
{
    if (modelsDir.trimmed().isEmpty()) {
        return defaultModelsDir();
    }
    QString dir = modelsDir.trimmed();
    if (dir.startsWith(QLatin1Char('~'))) {
        dir = QDir::homePath() + dir.mid(1);
    }
    QDir().mkpath(dir);
    return QDir::cleanPath(dir);
}

QString AppConfig::resolvedWavDir() const
{
    QString dir = wavDir.trimmed().isEmpty() ? defaultWavDir() : wavDir.trimmed();
    if (dir.startsWith(QLatin1Char('~'))) {
        dir = QDir::homePath() + dir.mid(1);
    }
    QDir().mkpath(dir);
    return QDir::cleanPath(dir);
}

void AppConfig::sanitize()
{
    beamSize = qBound(1, beamSize, 10);
    maxRetries = qBound(1, maxRetries, 10);
    sampleRate = qBound(8000, sampleRate, 96000);
    channels = qBound(1, channels, 2);
    chunkSize = qBound(256, chunkSize, 8192);
    maxRecordingSeconds = qBound(10, maxRecordingSeconds, 600);
    hotkey = hotkey.trimmed();
    if (hotkey.isEmpty()) {
        hotkey = QStringLiteral("ctrl+d");
    }
    windowHotkey = windowHotkey.trimmed();
    if (windowHotkey.isEmpty()) {
        windowHotkey = QStringLiteral("ctrl+shift+d");
    }
    // Identical record and window hotkeys are useless: give them both
    // sane defaults instead of letting one registration fail silently.
    if (hotkey.compare(windowHotkey, Qt::CaseInsensitive) == 0) {
        if (hotkey.compare(QStringLiteral("ctrl+d"), Qt::CaseInsensitive) != 0) {
            hotkey = QStringLiteral("ctrl+d");
        } else {
            windowHotkey = QStringLiteral("ctrl+shift+d");
        }
    }
    repeatHotkey = repeatHotkey.trimmed();
    model = model.trimmed();
    if (model.isEmpty()) {
        model = QStringLiteral("distil-large-v3");
    }
    language = language.trimmed();
    device = device.trimmed();
    if (device.isEmpty()) {
        device = QStringLiteral("auto");
    }
    computeType = computeType.trimmed();
    if (computeType.isEmpty()) {
        computeType = QStringLiteral("default");
    }
    inputDevice = inputDevice.trimmed();
    vadThreshold = qBound(1, vadThreshold, 100);
    vadSilenceMs = qBound(100, vadSilenceMs, 10000);

    const QStringList themes = { QStringLiteral("dark"),
                                 QStringLiteral("light"),
                                 QStringLiteral("amoled"),
                                 QStringLiteral("system") };
    if (!themes.contains(theme)) {
        theme = QStringLiteral("dark");
    }
    if (!isHexColor(accentColor)) {
        accentColor = QStringLiteral("#cba6f7");
    }
    const QStringList insertModes = { QStringLiteral("auto"),
                                      QStringLiteral("paste"),
                                      QStringLiteral("type") };
    if (!insertModes.contains(insertMode)) {
        insertMode = QStringLiteral("auto");
    }
    const QStringList formats = { QStringLiteral("sentence"),
                                  QStringLiteral("title"),
                                  QStringLiteral("upper"),
                                  QStringLiteral("lower") };
    if (!formats.contains(outputFormat)) {
        outputFormat = QStringLiteral("sentence");
    }
    for (auto &pair : customCommands) {
        pair.first = pair.first.trimmed();
        pair.second = pair.second.trimmed();
    }
    for (auto &pair : customReplacements) {
        pair.first = pair.first.trimmed();
        pair.second = pair.second.trimmed();
    }
}

void AppConfig::toJson(QJsonObject &out) const
{
    out[QStringLiteral("hotkey")] = hotkey;
    out[QStringLiteral("window_hotkey")] = windowHotkey;
    out[QStringLiteral("repeat_hotkey")] = repeatHotkey;
    out[QStringLiteral("language")] = language;
    out[QStringLiteral("model")] = model;
    out[QStringLiteral("device")] = device;
    out[QStringLiteral("compute_type")] = computeType;
    out[QStringLiteral("models_dir")] = modelsDir;
    out[QStringLiteral("input_device")] = inputDevice;
    out[QStringLiteral("beam_size")] = beamSize;
    out[QStringLiteral("max_retries")] = maxRetries;
    out[QStringLiteral("sample_rate")] = sampleRate;
    out[QStringLiteral("channels")] = channels;
    out[QStringLiteral("chunk_size")] = chunkSize;
    out[QStringLiteral("max_recording_seconds")] = maxRecordingSeconds;
    out[QStringLiteral("show_notifications")] = showNotifications;
    out[QStringLiteral("copy_to_clipboard")] = copyToClipboard;
    out[QStringLiteral("vad_enabled")] = vadEnabled;
    out[QStringLiteral("vad_threshold")] = vadThreshold;
    out[QStringLiteral("vad_silence_ms")] = vadSilenceMs;
    out[QStringLiteral("continuous_mode")] = continuousMode;
    out[QStringLiteral("punctuate")] = punctuate;
    out[QStringLiteral("text_commands")] = textCommands;
    out[QStringLiteral("correction_mode")] = correctionMode;
    out[QStringLiteral("emoji_commands")] = emojiCommands;
    out[QStringLiteral("date_time_commands")] = dateTimeCommands;
    out[QStringLiteral("undo_commands")] = undoCommands;
    out[QStringLiteral("fix_doubled_words")] = fixDoubledWords;
    out[QStringLiteral("output_format")] = outputFormat;
    out[QStringLiteral("voice_feedback")] = voiceFeedback;
    out[QStringLiteral("sound_effects")] = soundEffects;
    out[QStringLiteral("hide_window_while_recording")] = hideWindowWhileRecording;
    out[QStringLiteral("ask_before_quit")] = askBeforeQuit;
    out[QStringLiteral("insert_mode")] = insertMode;
    out[QStringLiteral("theme")] = theme;
    out[QStringLiteral("accent_color")] = accentColor;
    out[QStringLiteral("battery_saver_model")] = batterySaverModel;
    out[QStringLiteral("translate_to_english")] = translateToEnglish;
    out[QStringLiteral("save_recordings_wav")] = saveRecordingsWav;
    out[QStringLiteral("wav_dir")] = wavDir;
    out[QStringLiteral("stats_date")] = statsDate;
    out[QStringLiteral("stats_words_today")] = statsWordsToday;
    out[QStringLiteral("stats_sessions_today")] = statsSessionsToday;
    out[QStringLiteral("stats_words_all_time")] = statsWordsAllTime;
    out[QStringLiteral("stats_sessions_all_time")] = statsSessionsAllTime;
    writeStringPairs(customCommands, QStringLiteral("custom_commands"), out);
    writeStringPairs(customReplacements, QStringLiteral("custom_replacements"), out);
}

void AppConfig::fromJson(const QJsonObject &in)
{
    hotkey = in.value(QStringLiteral("hotkey")).toString(hotkey);
    windowHotkey = in.value(QStringLiteral("window_hotkey")).toString(windowHotkey);
    repeatHotkey = in.value(QStringLiteral("repeat_hotkey")).toString(repeatHotkey);
    language = in.value(QStringLiteral("language")).toString(language);
    model = in.value(QStringLiteral("model")).toString(model);
    device = in.value(QStringLiteral("device")).toString(device);
    computeType = in.value(QStringLiteral("compute_type")).toString(computeType);
    modelsDir = in.value(QStringLiteral("models_dir")).toString(modelsDir);
    inputDevice = in.value(QStringLiteral("input_device")).toString(inputDevice);
    beamSize = in.value(QStringLiteral("beam_size")).toInt(beamSize);
    maxRetries = in.value(QStringLiteral("max_retries")).toInt(maxRetries);
    sampleRate = in.value(QStringLiteral("sample_rate")).toInt(sampleRate);
    channels = in.value(QStringLiteral("channels")).toInt(channels);
    chunkSize = in.value(QStringLiteral("chunk_size")).toInt(chunkSize);
    if (in.contains(QStringLiteral("max_recording_seconds"))) {
        maxRecordingSeconds = in.value(QStringLiteral("max_recording_seconds")).toInt();
    }
    if (in.contains(QStringLiteral("show_notifications"))) {
        showNotifications = in.value(QStringLiteral("show_notifications")).toBool();
    }
    if (in.contains(QStringLiteral("copy_to_clipboard"))) {
        copyToClipboard = in.value(QStringLiteral("copy_to_clipboard")).toBool();
    }
    if (in.contains(QStringLiteral("vad_enabled"))) {
        vadEnabled = in.value(QStringLiteral("vad_enabled")).toBool();
    }
    if (in.contains(QStringLiteral("vad_threshold"))) {
        vadThreshold = in.value(QStringLiteral("vad_threshold")).toInt(vadThreshold);
    }
    if (in.contains(QStringLiteral("vad_silence_ms"))) {
        vadSilenceMs = in.value(QStringLiteral("vad_silence_ms")).toInt(vadSilenceMs);
    }
    if (in.contains(QStringLiteral("continuous_mode"))) {
        continuousMode = in.value(QStringLiteral("continuous_mode")).toBool();
    }
    if (in.contains(QStringLiteral("punctuate"))) {
        punctuate = in.value(QStringLiteral("punctuate")).toBool();
    }
    if (in.contains(QStringLiteral("text_commands"))) {
        textCommands = in.value(QStringLiteral("text_commands")).toBool();
    }
    if (in.contains(QStringLiteral("correction_mode"))) {
        correctionMode = in.value(QStringLiteral("correction_mode")).toBool();
    }
    if (in.contains(QStringLiteral("emoji_commands"))) {
        emojiCommands = in.value(QStringLiteral("emoji_commands")).toBool();
    }
    if (in.contains(QStringLiteral("date_time_commands"))) {
        dateTimeCommands = in.value(QStringLiteral("date_time_commands")).toBool();
    }
    if (in.contains(QStringLiteral("undo_commands"))) {
        undoCommands = in.value(QStringLiteral("undo_commands")).toBool();
    }
    if (in.contains(QStringLiteral("fix_doubled_words"))) {
        fixDoubledWords = in.value(QStringLiteral("fix_doubled_words")).toBool();
    }
    if (in.contains(QStringLiteral("output_format"))) {
        outputFormat = in.value(QStringLiteral("output_format")).toString(outputFormat);
    }
    if (in.contains(QStringLiteral("voice_feedback"))) {
        voiceFeedback = in.value(QStringLiteral("voice_feedback")).toBool();
    }
    if (in.contains(QStringLiteral("sound_effects"))) {
        soundEffects = in.value(QStringLiteral("sound_effects")).toBool();
    }
    if (in.contains(QStringLiteral("hide_window_while_recording"))) {
        hideWindowWhileRecording = in.value(QStringLiteral("hide_window_while_recording")).toBool();
    }
    if (in.contains(QStringLiteral("ask_before_quit"))) {
        askBeforeQuit = in.value(QStringLiteral("ask_before_quit")).toBool();
    }
    if (in.contains(QStringLiteral("insert_mode"))) {
        insertMode = in.value(QStringLiteral("insert_mode")).toString(insertMode);
    }
    if (in.contains(QStringLiteral("theme"))) {
        theme = in.value(QStringLiteral("theme")).toString(theme);
    }
    if (in.contains(QStringLiteral("accent_color"))) {
        accentColor = in.value(QStringLiteral("accent_color")).toString(accentColor);
    }
    if (in.contains(QStringLiteral("battery_saver_model"))) {
        batterySaverModel = in.value(QStringLiteral("battery_saver_model")).toBool();
    }
    if (in.contains(QStringLiteral("translate_to_english"))) {
        translateToEnglish = in.value(QStringLiteral("translate_to_english")).toBool();
    }
    if (in.contains(QStringLiteral("save_recordings_wav"))) {
        saveRecordingsWav = in.value(QStringLiteral("save_recordings_wav")).toBool();
    }
    if (in.contains(QStringLiteral("wav_dir"))) {
        wavDir = in.value(QStringLiteral("wav_dir")).toString(wavDir);
    }
    if (in.contains(QStringLiteral("stats_date"))) {
        statsDate = in.value(QStringLiteral("stats_date")).toString(statsDate);
    }
    if (in.contains(QStringLiteral("stats_words_today"))) {
        statsWordsToday = in.value(QStringLiteral("stats_words_today")).toInt();
    }
    if (in.contains(QStringLiteral("stats_sessions_today"))) {
        statsSessionsToday = in.value(QStringLiteral("stats_sessions_today")).toInt();
    }
    if (in.contains(QStringLiteral("stats_words_all_time"))) {
        statsWordsAllTime = in.value(QStringLiteral("stats_words_all_time")).toInteger();
    }
    if (in.contains(QStringLiteral("stats_sessions_all_time"))) {
        statsSessionsAllTime = in.value(QStringLiteral("stats_sessions_all_time")).toInteger();
    }
    readStringPairs(customCommands, QStringLiteral("custom_commands"), in);
    readStringPairs(customReplacements, QStringLiteral("custom_replacements"), in);
}

void AppConfig::writeStringPairs(const QVector<QPair<QString, QString>> &pairs,
                                 const QString &key, QJsonObject &out)
{
    QJsonArray arr;
    for (const auto &pair : pairs) {
        if (pair.first.isEmpty()) {
            continue;
        }
        QJsonObject obj;
        obj[QStringLiteral("phrase")] = pair.first;
        obj[QStringLiteral("text")] = pair.second;
        arr.append(obj);
    }
    out[key] = arr;
}

void AppConfig::readStringPairs(QVector<QPair<QString, QString>> &pairs,
                                const QString &key, const QJsonObject &in)
{
    pairs.clear();
    const QJsonArray arr = in.value(key).toArray();
    for (const QJsonValue &v : arr) {
        if (!v.isObject()) {
            continue;
        }
        const QJsonObject obj = v.toObject();
        pairs.append({ obj.value(QStringLiteral("phrase")).toString(),
                       obj.value(QStringLiteral("text")).toString() });
    }
}

AppConfig AppConfig::load()
{
    AppConfig cfg;
    QFile f(configPath());
    if (f.exists() && f.open(QIODevice::ReadOnly)) {
        const QJsonDocument doc = QJsonDocument::fromJson(f.readAll());
        if (doc.isObject()) {
            cfg.fromJson(doc.object());
        } else {
            qWarning("Failed to parse settings.json; using defaults");
        }
    }
    cfg.sanitize();
    return cfg;
}

void AppConfig::save() const
{
    AppConfig copy = *this;
    copy.sanitize();
    QJsonObject obj;
    copy.toJson(obj);

    const QString path = configPath();
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        f.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
        qInfo("Config saved successfully.");
    } else {
        qWarning("Failed to save config to %s", qUtf8Printable(path));
    }
}
