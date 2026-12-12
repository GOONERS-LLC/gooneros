#include "audio/AudioRecorder.h"

#include <QAudioSource>
#include <QDebug>
#include <QMediaDevices>
#include <QTimer>

namespace {

QString audioErrorText(QAudio::Error err)
{
    switch (err) {
    case QAudio::OpenError:      return QStringLiteral("the device is already in use or unavailable");
    case QAudio::IOError:        return QStringLiteral("an input/output error occurred");
    case QAudio::UnderrunError:  return QStringLiteral("an underrun error occurred");
    case QAudio::FatalError:     return QStringLiteral("a fatal audio error occurred");
    default:                     return QStringLiteral("an unknown audio error occurred");
    }
}

// Simple write-only sink that keeps the samples and a rolling peak for
// the VU meter.
class PcmSink : public QIODevice
{
public:
    explicit PcmSink(QByteArray &data, qreal &peak)
        : m_data(data), m_peak(peak)
    {
        open(QIODevice::WriteOnly | QIODevice::Unbuffered);
    }

    qint64 readData(char *, qint64) override { return -1; }

    qint64 writeData(const char *data, qint64 len) override
    {
        m_data.append(data, static_cast<int>(len));
        const qint16 *samples = reinterpret_cast<const qint16 *>(data);
        const int count = static_cast<int>(len) / 2;
        for (int i = 0; i < count; ++i) {
            const qreal v = qAbs(samples[i]) / 32768.0;
            if (v > m_peak) {
                m_peak = v;
            }
        }
        return len;
    }

private:
    QByteArray &m_data;
    qreal &m_peak;
};

} // namespace

AudioRecorder::AudioRecorder(QObject *parent)
    : QObject(parent)
{
}

AudioRecorder::~AudioRecorder()
{
    stop();
}

QString AudioRecorder::start(const QAudioDevice &device)
{
    if (m_active) {
        return QStringLiteral("Already recording.");
    }

    m_data.clear();
    m_paused = false;
    m_format.setSampleRate(16000);
    m_format.setChannelCount(1);
    m_format.setSampleFormat(QAudioFormat::Int16);

    const QAudioDevice dev = device.isNull() ? QMediaDevices::defaultAudioInput()
                                             : device;
    m_source = new QAudioSource(dev, m_format, this);
    connect(m_source, &QAudioSource::stateChanged, this, &AudioRecorder::onStateChanged);

    // Fall back to the device's native format if 16 kHz mono is refused;
    // the transcriber resamples whatever it gets.
    if (m_source->error() != QAudio::NoError) {
        delete m_source;
        m_format = dev.preferredFormat();
        m_source = new QAudioSource(dev, m_format, this);
        connect(m_source, &QAudioSource::stateChanged, this, &AudioRecorder::onStateChanged);
    }

    PcmSink *sink = new PcmSink(m_data, m_peak);
    m_source->start(sink);
    if (m_source->error() != QAudio::NoError) {
        const QString err = audioErrorText(m_source->error());
        delete m_source;
        m_source = nullptr;
        delete sink;
        qWarning("Failed to open audio input: %s", qUtf8Printable(err));
        return QStringLiteral("Could not open the microphone: %1").arg(err);
    }

    m_active = true;
    m_peak = 0.0;
    m_durationMs = 0;
    m_silenceStartMs = 0;
    m_silenceFired = false;

    // Feed the VU meter about 20 times per second.
    m_levelTimer = new QTimer(this);
    m_levelTimer->setInterval(50);
    connect(m_levelTimer, &QTimer::timeout, this, &AudioRecorder::onLevelTick);
    m_levelTimer->start();

    // Enforce the recording time limit.
    QTimer::singleShot(m_maxSeconds * 1000, this,
                       &AudioRecorder::onLimitReached);

    qInfo("Recording started on %s (%d Hz, %d ch), max %d s.",
          qUtf8Printable(dev.description()), m_format.sampleRate(),
          m_format.channelCount(), m_maxSeconds);
    return {};
}

void AudioRecorder::stop()
{
    if (!m_active) {
        return;
    }
    m_active = false;
    m_paused = false;

    if (m_levelTimer) {
        m_levelTimer->stop();
        m_levelTimer->deleteLater();
        m_levelTimer = nullptr;
    }

    if (m_source) {
        m_source->stop();
        m_source->deleteLater();
        m_source = nullptr;
    }

    updateDuration();

    qInfo("Recording stopped: %lld ms, %d bytes.",
          static_cast<long long>(m_durationMs), m_data.size());
    emit finished();
}

bool AudioRecorder::pause()
{
    if (!m_active || m_paused) {
        return false;
    }
    m_paused = true;
    if (m_source) {
        m_source->suspend();
    }
    qInfo("Recording paused.");
    return true;
}

bool AudioRecorder::resume()
{
    if (!m_active || !m_paused) {
        return false;
    }
    m_paused = false;
    if (m_source) {
        m_source->resume();
    }
    qInfo("Recording resumed.");
    return true;
}

QByteArray AudioRecorder::takeWav() const
{
    const int sampleRate = qMax(1, m_format.sampleRate());
    const int channels = qMax(1, m_format.channelCount());
    const int bits = m_format.bytesPerSample() * 8;
    const int bytesPerSec = sampleRate * channels * bits / 8;

    QByteArray wav;
    wav.reserve(44 + m_data.size());
    auto put = [&wav](const char *bytes, int n) { wav.append(bytes, n); };
    auto put32 = [&wav](quint32 v) {
        wav.append(static_cast<char>(v & 0xFF));
        wav.append(static_cast<char>((v >> 8) & 0xFF));
        wav.append(static_cast<char>((v >> 16) & 0xFF));
        wav.append(static_cast<char>((v >> 24) & 0xFF));
    };
    auto put16 = [&wav](quint16 v) {
        wav.append(static_cast<char>(v & 0xFF));
        wav.append(static_cast<char>((v >> 8) & 0xFF));
    };

    put("RIFF", 4);
    put32(static_cast<quint32>(36 + m_data.size()));
    put("WAVE", 4);
    put("fmt ", 4);
    put32(16);
    put16(1);                       // PCM
    put16(static_cast<quint16>(channels));
    put32(static_cast<quint32>(sampleRate));
    put32(static_cast<quint32>(bytesPerSec));
    put16(static_cast<quint16>(channels * bits / 8));
    put16(static_cast<quint16>(bits));
    put("data", 4);
    put32(static_cast<quint32>(m_data.size()));
    put(m_data.constData(), m_data.size());
    return wav;
}

void AudioRecorder::setVad(int threshold, int silenceMs)
{
    m_vadThreshold = qBound(0, threshold, 100);
    m_vadSilenceMs = qBound(100, silenceMs, 10000);
    qInfo("VAD configured: threshold=%d%%, silence=%dms",
          m_vadThreshold, m_vadSilenceMs);
}

void AudioRecorder::setMaxDuration(int seconds)
{
    m_maxSeconds = qBound(10, seconds, 600);
}

void AudioRecorder::updateDuration()
{
    const qint64 bytesPerSec =
        static_cast<qint64>(m_format.sampleRate()) * m_format.channelCount()
        * m_format.bytesPerSample();
    if (bytesPerSec > 0) {
        m_durationMs = m_data.size() * 1000 / bytesPerSec;
    }
}

void AudioRecorder::onLevelTick()
{
    if (!m_active) {
        return;
    }
    const qreal level = qBound(0.0, m_peak, 1.0);
    emit levelChanged(level);
    m_peak = 0.0;

    // Keep the running duration fresh (needed for VAD and the timer).
    updateDuration();

    // Voice activity detection: if enabled, track how long the input
    // has been below the silence threshold. When it exceeds the
    // configured duration, emit silenceDetected() so the controller
    // can auto-stop the recording.
    if (m_vadThreshold > 0 && !m_paused) {
        const int levelPercent = static_cast<int>(level * 100.0);
        if (levelPercent < m_vadThreshold) {
            if (m_silenceStartMs == 0) {
                m_silenceStartMs = m_durationMs;
            }
            const qint64 silenceDuration = m_durationMs - m_silenceStartMs;
            if (silenceDuration >= m_vadSilenceMs && !m_silenceFired) {
                m_silenceFired = true;
                qInfo("VAD: silence detected for %lld ms, auto-stopping.",
                      static_cast<long long>(silenceDuration));
                emit silenceDetected();
            }
        } else {
            m_silenceStartMs = 0;
            m_silenceFired = false;
        }
    }
}

void AudioRecorder::onLimitReached()
{
    if (!m_active) {
        return;
    }
    qWarning("Recording time limit reached (%d s).", m_maxSeconds);
    stop();
}

void AudioRecorder::onStateChanged()
{
    if (m_source && m_source->state() == QAudio::StoppedState
        && m_source->error() != QAudio::NoError) {
        m_active = false;
        const QString err = audioErrorText(m_source->error());
        m_source->deleteLater();
        m_source = nullptr;
        qWarning("Audio input failed: %s", qUtf8Printable(err));
        emit failed(QStringLiteral("The microphone stopped: %1").arg(err));
    }
}
