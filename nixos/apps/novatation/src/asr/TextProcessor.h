#pragma once

#include <QPair>
#include <QString>
#include <QVector>

// Post-processing for transcribed text. Handles:
//   - Text formatting commands ("new paragraph", "delete last word", etc.)
//   - Correction commands ("correct [word]" to fix mistakes)
//   - Emoji commands ("smiley face" -> emoji)
//   - Date/time commands ("insert date", "insert time")
//   - Capitalization, output case formats, doubled-word cleanup
//   - User-defined voice commands and word replacements
namespace TextProcessor {

struct Options
{
    bool commandsEnabled = true;
    bool correctionEnabled = true;
    bool emojiEnabled = true;
    bool dateTimeEnabled = true;
    bool fixDoubledWords = true;
    QString outputFormat = QStringLiteral("sentence"); // sentence|title|upper|lower
    QVector<QPair<QString, QString>> userCommands;     // phrase -> replacement
    QVector<QPair<QString, QString>> userReplacements; // word -> replacement
};

// Process the raw transcription text, applying commands, corrections,
// emoji and formatting according to the options. Returns processed text.
QString process(const QString &text, const Options &opts);

// Capitalize the first letter of each sentence and ensure proper
// punctuation. Called before text commands so commands operate on
// clean text.
QString capitalizeAndPunctuate(const QString &text);

} // namespace TextProcessor
