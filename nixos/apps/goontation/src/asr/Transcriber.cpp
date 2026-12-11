#include "asr/Transcriber.h"

#include <QDebug>
#include <QFileInfo>
#include <QVector>

#include <algorithm>
#include <cmath>
#include <mutex>
#include <thread>

#include "whisper.h"

namespace {

// Converts recorded PCM (any layout the mic delivered) into the
// 16 kHz mono float buffer whisper.cpp expects.
QVector<float> toWhisperSamples(const QByteArray &pcm, const QAudioFormat &fmt)
{
    if (pcm.isEmpty()) {
        return {};
    }

    const int srcChannels = qMax(1, fmt.channelCount());
    const int srcRate = qMax(1, fmt.sampleRate());

    // Step 1: decode to interleaved float, 0..1 amplitude.
    QVector<float> interleaved(pcm.size() / 2);
    const char *raw = pcm.constData();
    for (int i = 0; i < interleaved.size(); ++i) {
        qint16 s;
        memcpy(&s, raw + i * 2, 2);
        interleaved[i] = s / 32768.0f;
    }

    // Step 2: mix down to mono.
    QVector<float> mono(interleaved.size() / srcChannels);
    for (int i = 0; i < mono.size(); ++i) {
        float acc = 0.0f;
        for (int c = 0; c < srcChannels; ++c) {
            acc += interleaved[i * srcChannels + c];
        }
        mono[i] = acc / static_cast<float>(srcChannels);
    }

    // Step 3: resample linearly to 16 kHz if needed.
    if (srcRate == 16000) {
        return mono;
    }
    const qint64 outCount =
        static_cast<qint64>(mono.size()) * 16000 / srcRate;
    QVector<float> out(static_cast<int>(outCount));
    const double ratio = static_cast<double>(srcRate) / 16000.0;
    for (qint64 i = 0; i < outCount; ++i) {
        const double pos = i * ratio;
        const int i0 = static_cast<int>(std::floor(pos));
        const int i1 = qMin(i0 + 1, mono.size() - 1);
        const double frac = pos - i0;
        out[static_cast<int>(i)] = static_cast<float>(
            mono[i0] * (1.0 - frac) + mono[i1] * frac);
    }
    return out;
}

} // namespace

Transcriber::Transcriber(QObject *parent)
    : QObject(parent)
{
}

Transcriber::~Transcriber()
{
    // Never destroy a whisper context mid-inference.
    while (m_busy) {
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    std::lock_guard<std::mutex> lock(m_mutex);
    unloadLocked();
}

void Transcriber::configure(const QString &modelPath, const QString &language,
                            int beamSize, bool useGpu, const QString &prompt,
                            bool translateToEnglish)
{
    std::lock_guard<std::mutex> lock(m_mutex);
    if (m_modelPath == modelPath && m_language == language
        && m_beamSize == beamSize && m_useGpu == useGpu
        && m_prompt == prompt && m_translate == translateToEnglish
        && m_configured) {
        return;
    }
    m_modelPath = modelPath;
    m_language = language;
    m_prompt = prompt;
    m_beamSize = qBound(1, beamSize, 10);
    m_useGpu = useGpu;
    m_translate = translateToEnglish;
    m_configured = true;
    unloadLocked();
}

void Transcriber::transcribe(QByteArray pcm, QAudioFormat format)
{
    if (m_busy.exchange(true)) {
        emit failed(QStringLiteral("A transcription is already running."));
        return;
    }

    std::thread([this, pcm = std::move(pcm), format]() {
        worker(std::move(pcm), format);
    }).detach();
}

void Transcriber::worker(QByteArray pcm, QAudioFormat format)
{
    QString language;
    QString prompt;
    int beamSize;
    bool translate;
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        loadModelLocked();
        if (!m_ctx) {
            m_busy = false;
            emit failed(QStringLiteral(
                "The model could not be loaded. Download it from the Model Manager."));
            return;
        }
        language = m_language;
        prompt = m_prompt;
        beamSize = m_beamSize;
        translate = m_translate;
    }

    const QVector<float> samples = toWhisperSamples(pcm, format);
    if (samples.isEmpty()) {
        m_busy = false;
        emit failed(QStringLiteral("No audio was captured."));
        return;
    }

    whisper_full_params params = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    if (beamSize > 1) {
        params = whisper_full_default_params(WHISPER_SAMPLING_BEAM_SEARCH);
        params.beam_search.beam_size = beamSize;
    }
    params.n_threads = qMax(1, static_cast<int>(std::thread::hardware_concurrency()));
    const QByteArray langUtf8 = language.isEmpty() ? QByteArray("auto")
                                                   : language.toUtf8();
    params.language = langUtf8.constData();
    params.translate = translate;
    params.print_progress = false;
    params.print_realtime = false;
    params.print_timestamps = false;
    params.no_timestamps = true;
    params.no_context = true;
    // Optional context prompt to guide punctuation and capitalization.
    const QByteArray promptUtf8 = prompt.toUtf8();
    if (!promptUtf8.isEmpty()) {
        params.initial_prompt = promptUtf8.constData();
    }
    params.progress_callback = [](whisper_context *, whisper_state *,
                                  int progress, void *userData) {
        auto *self = static_cast<Transcriber *>(userData);
        QMetaObject::invokeMethod(self, [self, progress]() {
            self->progress(qBound(0, progress, 100));
        }, Qt::QueuedConnection);
    };
    params.progress_callback_user_data = this;

    qInfo("Transcribing %d samples (%d ms)...", samples.size(),
          samples.size() * 1000 / 16000);

    const int ret = whisper_full(m_ctx, params, samples.constData(),
                                 samples.size());
    if (ret != 0) {
        m_busy = false;
        emit failed(QStringLiteral("Whisper failed with code %1.").arg(ret));
        return;
    }

    QStringList segments;
    const int n = whisper_full_n_segments(m_ctx);
    for (int i = 0; i < n; ++i) {
        const char *text = whisper_full_get_segment_text(m_ctx, i);
        if (text && *text) {
            segments << QString::fromUtf8(text).trimmed();
        }
    }
    const QString result = segments.join(QLatin1Char(' ')).trimmed();
    qInfo("Transcription complete: %d segments, %d chars.",
          n, result.size());

    m_busy = false;
    emit progress(100);
    emit finished(result);
}

void Transcriber::loadModelLocked()
{
    if (m_ctx) {
        return;
    }
    if (m_modelPath.isEmpty() || !QFileInfo::exists(m_modelPath)) {
        return;
    }

    whisper_context_params cparams = whisper_context_default_params();
    cparams.use_gpu = m_useGpu;
#ifdef GOONTATION_WITH_CUDA
    cparams.gpu_device = 0;
#else
    if (m_useGpu) {
        // GPU requested but the build has no GPU backend compiled in.
        cparams.use_gpu = false;
    }
#endif

    whisper_context *ctx =
        whisper_init_from_file_with_params(m_modelPath.toUtf8().constData(),
                                           cparams);
    if (!ctx) {
        qCritical("Failed to initialize whisper model: %s",
                  qUtf8Printable(m_modelPath));
        return;
    }
    m_ctx = ctx;
    qInfo("Model loaded: %s", qUtf8Printable(QFileInfo(m_modelPath).fileName()));
}

void Transcriber::unloadLocked()
{
    if (m_ctx) {
        whisper_free(m_ctx);
        m_ctx = nullptr;
    }
}
