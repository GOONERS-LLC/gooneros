#include "app/ModelCatalog.h"

#include <QFileInfo>

namespace ModelCatalog {

namespace {
QList<ModelEntry> buildCatalog()
{
    QList<ModelEntry> list;

    {
        ModelEntry e;
        e.id = QStringLiteral("tiny");
        e.label = QStringLiteral("tiny - fastest, smallest");
        e.description = QStringLiteral(
            "Smallest model. Low accuracy but runs on anything, even an old CPU.");
        e.sizeText = QStringLiteral("~75 MB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-tiny.bin");
        e.quantFile = QStringLiteral("ggml-tiny-q5_1.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("base");
        e.label = QStringLiteral("base - fast, lightweight");
        e.description = QStringLiteral(
            "Lightweight multilingual model. Fast on any CPU, decent accuracy.");
        e.sizeText = QStringLiteral("~140 MB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-base.bin");
        e.quantFile = QStringLiteral("ggml-base-q5_1.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("small");
        e.label = QStringLiteral("small - good balance");
        e.description = QStringLiteral(
            "Good accuracy / speed balance. Runs well on modest hardware.");
        e.sizeText = QStringLiteral("~460 MB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-small.bin");
        e.quantFile = QStringLiteral("ggml-small-q5_1.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("medium");
        e.label = QStringLiteral("medium - strong accuracy");
        e.description = QStringLiteral(
            "Deeper than small with noticeably better accuracy. Requires a GPU for real-time use.");
        e.sizeText = QStringLiteral("~1.5 GB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-medium.bin");
        e.quantFile = QStringLiteral("ggml-medium-q5_0.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("large-v3");
        e.label = QStringLiteral("large-v3 - highest quality");
        e.description = QStringLiteral(
            "Full-size large-v3, the most accurate publicly available Whisper model. Requires GPU with 4 GB+ VRAM.");
        e.sizeText = QStringLiteral("~3.1 GB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-large-v3.bin");
        e.quantFile = QStringLiteral("ggml-large-v3-q5_0.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("large-v3-turbo");
        e.label = QStringLiteral("large-v3-turbo - turbo quality");
        e.description = QStringLiteral(
            "Turbo-converted large-v3. Near-identical quality to full large-v3 but roughly twice as fast.");
        e.sizeText = QStringLiteral("~1.6 GB");
        e.repoId = QStringLiteral("ggerganov/whisper.cpp");
        e.file = QStringLiteral("ggml-large-v3-turbo.bin");
        e.quantFile = QStringLiteral("ggml-large-v3-turbo-q5_0.bin");
        e.multilingual = true;
        list.append(e);
    }
    {
        ModelEntry e;
        e.id = QStringLiteral("distil-large-v3");
        e.label = QStringLiteral("distil-large-v3 - balanced");
        e.description = QStringLiteral(
            "Distilled large-v3. Best speed/accuracy trade-off for CPU users.");
        e.sizeText = QStringLiteral("~1.6 GB");
        e.repoId = QStringLiteral("distil-whisper/distil-large-v3-ggml");
        e.file = QStringLiteral("ggml-distil-large-v3.bin");
        e.quantFile = QString();
        e.multilingual = true;
        list.append(e);
    }

    return list;
}

const QList<ModelEntry> &catalog()
{
    static const QList<ModelEntry> entries = buildCatalog();
    return entries;
}

} // namespace

const QList<ModelEntry> &all()
{
    return catalog();
}

const ModelEntry *find(const QString &id)
{
    for (const ModelEntry &e : catalog()) {
        if (e.id == id) {
            return &e;
        }
    }
    return nullptr;
}

QString fileNameForCompute(const ModelEntry &entry, const QString &computeType)
{
    const bool wantQuantized =
        computeType == QLatin1String("int8") ||
        computeType == QLatin1String("int8_float16");
    if (wantQuantized && !entry.quantFile.isEmpty()) {
        return entry.quantFile;
    }
    return entry.file;
}

QString directUrl(const ModelEntry &entry, const QString &file)
{
    return QStringLiteral("https://huggingface.co/%1/resolve/main/%2")
        .arg(entry.repoId, file);
}

QString userAgent()
{
    return QStringLiteral("Goontation/1.0");
}

} // namespace ModelCatalog
