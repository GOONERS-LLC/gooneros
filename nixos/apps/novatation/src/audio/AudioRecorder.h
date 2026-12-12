#pragma once

#include <QAudioDevice>
#include <QAudioFormat>
#include <QByteArray>
#include <QIODevice>
#include <QObject>

class QAudioSource;
class QTimer;

// Records from the chosen microphone as 16-bit PCM. The requested
// format is 16 kHz mono; devices that cannot provide it natively are
// recorded in their preferred format and resampled downstream in the
// transcriber. Audio is accumulated in memory (a configurable cap keeps
// this well under a few tens of MB).
class AudioRecorder : public QObject
{
    Q_OBJECT
public:
    explicit AudioRecorder(QObject *parent = nullptr);
    ~AudioRecorder() override;

    // Returns an empty string on success, else a user-facing error.
    QString start(const QAudioDevice &device);
    void stop();

    // Pause/resume capture without stopping. Returns false if the
    // recorder is not active.
    bool pause();
    bool resume();
    bool isPaused() const { return m_paused; }

    bool isActive() const { return m_active; }

    // The recorded audio (PCM, format() gives the layout).
    QByteArray takeData() { return m_data; }
    // The recording as a complete WAV file (header + PCM).
    QByteArray takeWav() const;
    QAudioFormat format() const { return m_format; }
    qint64 durationMs() const { return m_durationMs; }

    // Configure voice activity detection for auto-stop.
    // threshold is 0..100 (percentage of peak), silenceMs is the
    // duration of continuous silence before auto-stop fires.
    void setVad(int threshold, int silenceMs);

    // Longest recording in seconds; the recorder stops automatically.
    void setMaxDuration(int seconds);

signals:
    // Rough input level 0..1 for the VU meter, throttled.
    void levelChanged(qreal level);
    // Stopped normally (or by the time limit).
    void finished();
    // Stopped because the mic failed mid-recording.
    void failed(const QString &error);
    // VAD: silence detected for the configured duration.
    void silenceDetected();

private:
    void onLimitReached();
    void onStateChanged();
    void onLevelTick();
    void updateDuration();

    QAudioSource *m_source = nullptr;
    QAudioFormat m_format;
    QByteArray m_data;
    qint64 m_durationMs = 0;
    qreal m_peak = 0.0;
    QTimer *m_levelTimer = nullptr;
    bool m_active = false;
    bool m_paused = false;
    int m_maxSeconds = 300;
    // VAD state
    int m_vadThreshold = 0;       // 0 = disabled
    int m_vadSilenceMs = 1000;
    qint64 m_silenceStartMs = 0;
    bool m_silenceFired = false;
};
