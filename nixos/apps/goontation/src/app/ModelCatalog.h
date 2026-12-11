#pragma once

#include <QString>
#include <QStringList>

// The downloadable speech models. Goontation uses whisper.cpp (GGML)
// models fetched over HTTPS directly from Hugging Face; the model file
// chosen depends on the configured compute type (quantized vs fp32).
struct ModelEntry
{
    QString id;          // stable identifier stored in config
    QString label;       // short human label
    QString description; // longer help text
    QString sizeText;    // e.g. "~140 MB"
    QString repoId;      // Hugging Face repo
    QString file;        // fp32 model file in the repo
    QString quantFile;   // quantized model file ("" = none available)
    bool multilingual = true;
};

namespace ModelCatalog {

// The seven entries, ordered by speed.
const QList<ModelEntry> &all();

const ModelEntry *find(const QString &id);

// Filename actually used for the given compute type. "int8" / "int8_float16"
// prefer the quantized build when one exists, everything else uses fp32.
QString fileNameForCompute(const ModelEntry &entry, const QString &computeType);

QString directUrl(const ModelEntry &entry, const QString &file);

QString userAgent();

} // namespace ModelCatalog
