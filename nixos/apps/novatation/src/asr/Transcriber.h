#pragma once

#include <QAudioFormat>
#include <QByteArray>
#include <QObject>
#include <QString>

#include <atomic>
#include <memory>
#include <mutex>

struct whisper_context;

// Runs whisper.cpp transcription on a worker thread so the UI never
// blocks. The model is loaded lazily on the first transcription and
// kept resident afterwards; it is reloaded automatically when the model
// path or device selection changes. Only one transcription runs at a
// time; requests made while busy fail with an error.
class Transcriber : public QObject
{
    Q_OBJECT
public:
    explicit Transcriber(QObject *parent = nullptr);
    ~Transcriber() override;

    // "" = auto-detect language. beamSize 1 = greedy decoding.
    // prompt is an optional context prompt to guide punctuation/capitalization.
    // translateToEnglish makes whisper translate any language to English.
    void configure(const QString &modelPath, const QString &language,
                   int beamSize, bool useGpu, const QString &prompt = QString(),
                   bool translateToEnglish = false);

    // Converts/resamples the recording to 16 kHz mono float and
    // transcribes asynchronously. Takes ownership of the data.
    void transcribe(QByteArray pcm, QAudioFormat format);

    bool isBusy() const { return m_busy; }

signals:
    void progress(int percent);
    void finished(const QString &text);
    void failed(const QString &error);

private:
    void worker(QByteArray pcm, QAudioFormat format);
    void loadModelLocked();
    void unloadLocked();

    std::mutex m_mutex;
    whisper_context *m_ctx = nullptr;
    QString m_modelPath;
    QString m_language;
    QString m_prompt;
    int m_beamSize = 1;
    bool m_useGpu = true;
    bool m_translate = false;
    bool m_configured = false;

    std::atomic<bool> m_busy{false};
};
