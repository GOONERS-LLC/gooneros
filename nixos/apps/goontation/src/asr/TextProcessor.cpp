#include "asr/TextProcessor.h"

#include <QDate>
#include <QDateTime>
#include <QDebug>
#include <QRegularExpression>
#include <QStringList>
#include <QTime>

namespace TextProcessor {

namespace {

// Phrases that map to emoji. Kept deliberately phrase-like so ordinary
// words ("star") are never accidentally replaced mid-sentence.
const QList<QPair<QString, QString>> kEmoji = {
    { "smiley face", "\U0001F60A" },
    { "smiley", "\U0001F60A" },
    { "winky face", "\U0001F609" },
    { "wink face", "\U0001F609" },
    { "laughing face", "\U0001F602" },
    { "laugh out loud", "\U0001F602" },
    { "crying face", "\U0001F622" },
    { "sad face", "\U0001F622" },
    { "angry face", "\U0001F621" },
    { "cool face", "\U0001F60E" },
    { "sunglasses face", "\U0001F60E" },
    { "thumbs up", "\U0001F44D" },
    { "thumbs down", "\U0001F44E" },
    { "clapping hands", "\U0001F44F" },
    { "waving hand", "\U0001F44B" },
    { "waving", "\U0001F44B" },
    { "party popper", "\U0001F389" },
    { "party", "\U0001F389" },
    { "fire", "\U0001F525" },
    { "flame", "\U0001F525" },
    { "heart", "\u2764\uFE0F" },
    { "red heart", "\u2764\uFE0F" },
    { "broken heart", "\U0001F494" },
    { "star", "\u2B50" },
    { "sparkles", "\u2728" },
    { "sun", "\u2600\uFE0F" },
    { "moon", "\U0001F319" },
    { "rainbow", "\U0001F308" },
    { "cloud", "\u2601\uFE0F" },
    { "snowflake", "\u2744\uFE0F" },
    { "lightning", "\u26A1" },
    { "thunderbolt", "\u26A1" },
    { "check mark", "\u2705" },
    { "checkmark", "\u2705" },
    { "cross mark", "\u274C" },
    { "x mark", "\u274C" },
    { "warning sign", "\u26A0\uFE0F" },
    { "exclamation", "\u2757" },
    { "question mark emoji", "\u2753" },
    { "question emoji", "\u2753" },
    { "skull", "\U0001F480" },
    { "ghost", "\U0001F47B" },
    { "alien", "\U0001F47D" },
    { "robot face", "\U0001F916" },
    { "robot", "\U0001F916" },
    { "unicorn", "\U0001F984" },
    { "cat face", "\U0001F431" },
    { "dog face", "\U0001F436" },
    { "paw prints", "\U0001F43E" },
    { "frog", "\U0001F438" },
    { "bee", "\U0001F41D" },
    { "butterfly", "\U0001F98B" },
    { "turtle", "\U0001F422" },
    { "octopus", "\U0001F419" },
    { "fish", "\U0001F41F" },
    { "whale", "\U0001F433" },
    { "dolphin", "\U0001F42C" },
    { "pizza", "\U0001F355" },
    { "burger", "\U0001F354" },
    { "hamburger", "\U0001F354" },
    { "hot dog", "\U0001F32D" },
    { "french fries", "\U0001F35F" },
    { "taco", "\U0001F32E" },
    { "sushi", "\U0001F363" },
    { "cake", "\U0001F382" },
    { "birthday cake", "\U0001F382" },
    { "ice cream", "\U0001F366" },
    { "chocolate", "\U0001F36B" },
    { "candy", "\U0001F36C" },
    { "coffee", "\u2615" },
    { "tea", "\U0001F375" },
    { "beer", "\U0001F37A" },
    { "wine glass", "\U0001F377" },
    { "champagne", "\U0001F37E" },
    { "apple", "\U0001F34E" },
    { "banana", "\U0001F34C" },
    { "grapes", "\U0001F347" },
    { "watermelon", "\U0001F349" },
    { "orange fruit", "\U0001F34A" },
    { "lemon", "\U0001F34B" },
    { "strawberry", "\U0001F353" },
    { "cherries", "\U0001F352" },
    { "peach", "\U0001F351" },
    { "avocado", "\U0001F951" },
    { "broccoli", "\U0001F966" },
    { "carrot", "\U0001F955" },
    { "corn", "\U0001F33D" },
    { "mushroom", "\U0001F344" },
    { "bread", "\U0001F35E" },
    { "egg", "\U0001F95A" },
    { "bacon", "\U0001F953" },
    { "cheese", "\U0001F9C0" },
    { "globe", "\U0001F30E" },
    { "world", "\U0001F30E" },
    { "earth", "\U0001F30D" },
    { "rocket", "\U0001F680" },
    { "airplane", "\u2708\uFE0F" },
    { "plane", "\u2708\uFE0F" },
    { "car", "\U0001F697" },
    { "taxi", "\U0001F695" },
    { "bus", "\U0001F68C" },
    { "train", "\U0001F686" },
    { "bicycle", "\U0001F6B2" },
    { "bike", "\U0001F6B2" },
    { "house", "\U0001F3E0" },
    { "home", "\U0001F3E0" },
    { "school", "\U0001F3EB" },
    { "hospital", "\U0001F3E5" },
    { "church", "\u26EA" },
    { "laptop", "\U0001F4BB" },
    { "computer", "\U0001F4BB" },
    { "phone", "\U0001F4F1" },
    { "mobile phone", "\U0001F4F1" },
    { "camera", "\U0001F4F7" },
    { "television", "\U0001F4FA" },
    { "tv", "\U0001F4FA" },
    { "headphones", "\U0001F3A7" },
    { "music note", "\U0001F3B5" },
    { "musical note", "\U0001F3B5" },
    { "guitar", "\U0001F3B8" },
    { "piano", "\U0001F3B9" },
    { "drum", "\U0001F941" },
    { "microphone", "\U0001F3A4" },
    { "book", "\U0001F4D6" },
    { "books", "\U0001F4DA" },
    { "pencil", "\u270F\uFE0F" },
    { "pen", "\U0001F58A\uFE0F" },
    { "paperclip", "\U0001F4CE" },
    { "scissors", "\u2702\uFE0F" },
    { "magnifying glass", "\U0001F50D" },
    { "search", "\U0001F50D" },
    { "light bulb", "\U0001F4A1" },
    { "bulb", "\U0001F4A1" },
    { "gear", "\u2699\uFE0F" },
    { "wrench", "\U0001F527" },
    { "hammer", "\U0001F528" },
    { "key", "\U0001F511" },
    { "lock", "\U0001F512" },
    { "padlock", "\U0001F512" },
    { "unlock", "\U0001F513" },
    { "hourglass", "\u231B" },
    { "clock", "\U0001F553" },
    { "alarm clock", "\u23F0" },
    { "calendar", "\U0001F4C5" },
    { "money", "\U0001F4B0" },
    { "money bag", "\U0001F4B0" },
    { "dollar bill", "\U0001F4B5" },
    { "credit card", "\U0001F4B3" },
    { "gift", "\U0001F381" },
    { "present", "\U0001F381" },
    { "balloon", "\U0001F388" },
    { "confetti", "\U0001F38A" },
    { "crown", "\U0001F451" },
    { "trophy", "\U0001F3C6" },
    { "medal", "\U0001F3C5" },
    { "gem", "\U0001F48E" },
    { "diamond", "\U0001F48E" },
    { "ring", "\U0001F48D" },
    { "crystal ball", "\U0001F52E" },
    { "magic wand", "\U0001FA84" },
    { "sword", "\U0001F5E1\uFE0F" },
    { "shield", "\U0001F6E1\uFE0F" },
    { "bow and arrow", "\U0001F3F9" },
    { "flag", "\U0001F3F3\uFE0F" },
    { "victory hand", "\u270C\uFE0F" },
    { "peace sign", "\u270C\uFE0F" },
    { "muscle", "\U0001F4AA" },
    { "fist", "\u270A" },
    { "handshake", "\U0001F91D" },
    { "folded hands", "\U0001F64F" },
    { "prayer", "\U0001F64F" },
    { "thinking face", "\U0001F914" },
    { "hmm", "\U0001F914" },
    { "shocked face", "\U0001F62E" },
    { "surprised face", "\U0001F62E" },
    { "sleeping face", "\U0001F634" },
    { "tired face", "\U0001F62B" },
    { "sick face", "\U0001F922" },
    { "nerd face", "\U0001F913" },
    { "nerd", "\U0001F913" },
    { "genie", "\U0001F9DE" },
    { "mermaid", "\U0001F9DC" },
    { "pirate flag", "\U0001F3F4\u200D\u2620\uFE0F" },
};

// Words that legitimately appear doubled in English. Everything else is
// treated as a stutter ("the the", "and and", ...).
const QStringList kLegitDoubles = {
    "had", "that", "so", "no", "then", "what",
};

QString sentenceCase(const QString &text)
{
    QString result = text;
    if (result.isEmpty()) {
        return result;
    }
    result[0] = result.at(0).toUpper();
    QRegularExpression sentenceEnd("([.!?])\\s+([a-z])");
    QRegularExpressionMatchIterator it = sentenceEnd.globalMatch(result);
    QStringList replacements;
    while (it.hasNext()) {
        QRegularExpressionMatch match = it.next();
        replacements << match.captured(0)
                     << match.captured(1) + QLatin1Char(' ') + match.captured(2).toUpper();
    }
    for (int i = 0; i + 1 < replacements.size(); i += 2) {
        result.replace(replacements[i], replacements[i + 1]);
    }
    return result;
}

QString titleCase(const QString &text)
{
    QStringList words = text.split(QLatin1Char(' '), Qt::SkipEmptyParts);
    const QStringList small = { QStringLiteral("a"), QStringLiteral("an"),
                                QStringLiteral("the"), QStringLiteral("and"),
                                QStringLiteral("or"), QStringLiteral("but"),
                                QStringLiteral("of"), QStringLiteral("for"),
                                QStringLiteral("nor"), QStringLiteral("on"),
                                QStringLiteral("at"), QStringLiteral("to"),
                                QStringLiteral("from"), QStringLiteral("by"),
                                QStringLiteral("with"), QStringLiteral("in"),
                                QStringLiteral("is"), QStringLiteral("as") };
    for (int i = 0; i < words.size(); ++i) {
        if (i > 0 && i < words.size() - 1 && small.contains(words[i].toLower())) {
            continue;
        }
        QString w = words[i];
        if (!w.isEmpty()) {
            w[0] = w.at(0).toUpper();
        }
        words[i] = w;
    }
    return words.join(QLatin1Char(' '));
}

// Fix "the the" / "and and" type repetitions, skipping legitimate ones.
QString fixDoubled(const QString &text)
{
    QString result = text;
    const QRegularExpression re("\\b(\\w{2,})\\s+\\1\\b",
                                QRegularExpression::CaseInsensitiveOption);
    for (int guard = 0; guard < 8; ++guard) {
        QRegularExpressionMatchIterator it = re.globalMatch(result);
        bool changed = false;
        QList<QPair<QString, QString>> fixes;
        while (it.hasNext()) {
            QRegularExpressionMatch m = it.next();
            const QString word = m.captured(1);
            if (kLegitDoubles.contains(word.toLower())) {
                continue;
            }
            fixes.append({ m.captured(0), word });
        }
        for (const auto &fix : fixes) {
            if (result.contains(fix.first)) {
                result.replace(fix.first, fix.second);
                changed = true;
            }
        }
        if (!changed) {
            break;
        }
    }
    return result;
}

void applyWholePhrase(QString &result, const QString &phrase, const QString &replacement)
{
    if (phrase.isEmpty()) {
        return;
    }
    const QString pattern = QStringLiteral("\\b%1\\b")
                                .arg(QRegularExpression::escape(phrase));
    result.replace(QRegularExpression(pattern,
                                      QRegularExpression::CaseInsensitiveOption),
                   replacement);
}

} // namespace

QString capitalizeAndPunctuate(const QString &text)
{
    QString result = text;

    // Fix lowercase "i" as a standalone word → "I"
    result.replace(QRegularExpression("\\bi\\b"), "I");

    // Capitalize the first letter of the text.
    if (!result.isEmpty()) {
        result[0] = result[0].toUpper();
    }

    // Capitalize after sentence-ending punctuation.
    QRegularExpression sentenceEnd("([.!?])\\s+([a-z])");
    QRegularExpressionMatchIterator it = sentenceEnd.globalMatch(result);
    QStringList replacements;
    while (it.hasNext()) {
        QRegularExpressionMatch match = it.next();
        QString replacement = match.captured(1) + " " + match.captured(2).toUpper();
        replacements << match.captured(0) << replacement;
    }
    for (int i = 0; i + 1 < replacements.size(); i += 2) {
        result.replace(replacements[i], replacements[i + 1]);
    }

    return result;
}

// Process text formatting commands like "new paragraph", "delete last word", etc.
QString processCommands(const QString &text)
{
    QString result = text;

    // "new paragraph" → double newline
    result.replace(QRegularExpression("\\bnew paragraph\\b",
                                    QRegularExpression::CaseInsensitiveOption),
                   "\n\n");

    // "new line" → single newline
    result.replace(QRegularExpression("\\bnew line\\b",
                                    QRegularExpression::CaseInsensitiveOption),
                   "\n");

    // "delete last word" → remove the last word
    result.replace(QRegularExpression("\\bdelete last word\\b",
                                    QRegularExpression::CaseInsensitiveOption),
                   QString());

    // "delete last sentence" → remove the last sentence
    result.replace(QRegularExpression("\\bdelete last sentence\\b",
                                    QRegularExpression::CaseInsensitiveOption),
                   QString());

    // Punctuation commands
    struct { const char *cmd; const char *replacement; } punctCmds[] = {
        {"period", "."},
        {"comma", ","},
        {"question mark", "?"},
        {"exclamation mark", "!"},
        {"colon", ":"},
        {"semicolon", ";"},
        {"dash", "-"},
        {"hyphen", "-"},
        {"quote", "\""},
        {"open quote", "\""},
        {"close quote", "\""},
        {"apostrophe", "'"},
        {"open parenthesis", "("},
        {"close parenthesis", ")"},
        {"open bracket", "["},
        {"close bracket", "]"},
        {"open brace", "{"},
        {"close brace", "}"},
        {"less than", "<"},
        {"greater than", ">"},
        {"equals", "="},
        {"plus", "+"},
        {"multiply", "*"},
        {"divide", "/"},
        {"percent", "%"},
        {"ampersand", "&"},
        {"at sign", "@"},
        {"hash", "#"},
        {"dollar sign", "$"},
        {"pound sign", "\u00a3"},
        {"euro sign", "\u20ac"},
        {"copyright", "\u00a9"},
        {"registered", "\u00ae"},
        {"trademark", "\u2122"},
        {"new paragraph", "\n\n"},
        {"new line", "\n"},
    };

    for (const auto &cmd : punctCmds) {
        result.replace(
            QRegularExpression(QString("\\b%1\\b").arg(cmd.cmd),
                               QRegularExpression::CaseInsensitiveOption),
            QString(cmd.replacement));
    }

    // Clean up extra spaces left by command removal.
    result.replace(QRegularExpression("  +"), " ");
    result.replace(QRegularExpression(" \n"), "\n");
    result.replace(QRegularExpression("\n "), "\n");

    return result;
}

// Process correction commands like "correct [word]" or "delete [word]".
QString processCorrections(const QString &text)
{
    QString result = text;

    // "delete [word]" → remove the word
    QRegularExpression deleteWordRe("\\bdelete (\\w+)\\b",
                                    QRegularExpression::CaseInsensitiveOption);
    QRegularExpressionMatchIterator it = deleteWordRe.globalMatch(result);
    QStringList toRemove;
    while (it.hasNext()) {
        QRegularExpressionMatch match = it.next();
        toRemove << match.captured(1);
    }
    for (const QString &word : toRemove) {
        QRegularExpression re(QString("\\b%1\\b").arg(
            QRegularExpression::escape(word)),
            QRegularExpression::CaseInsensitiveOption);
        result.remove(re);
    }
    // Remove the "delete [word]" commands themselves
    result.remove(deleteWordRe);

    // "correct [word]" → remove the word (user will re-dictate)
    QRegularExpression correctWordRe("\\bcorrect (\\w+)\\b",
                                   QRegularExpression::CaseInsensitiveOption);
    it = correctWordRe.globalMatch(result);
    toRemove.clear();
    while (it.hasNext()) {
        QRegularExpressionMatch match = it.next();
        toRemove << match.captured(1);
    }
    for (const QString &word : toRemove) {
        QRegularExpression re(QString("\\b%1\\b").arg(
            QRegularExpression::escape(word)),
            QRegularExpression::CaseInsensitiveOption);
        result.remove(re);
    }
    // Remove the "correct [word]" commands themselves
    result.remove(correctWordRe);

    // "replace [word] with [new word]" → replace the word
    QRegularExpression replaceRe("\\breplace (\\w+) with (\\w+)\\b",
                                 QRegularExpression::CaseInsensitiveOption);
    it = replaceRe.globalMatch(result);
    while (it.hasNext()) {
        QRegularExpressionMatch match = it.next();
        QString oldWord = match.captured(1);
        QString newWord = match.captured(2);
        QRegularExpression re(QString("\\b%1\\b").arg(
            QRegularExpression::escape(oldWord)),
            QRegularExpression::CaseInsensitiveOption);
        result.replace(re, newWord);
    }
    // Remove the "replace ... with ..." commands themselves
    result.remove(replaceRe);

    // Clean up extra spaces.
    result.replace(QRegularExpression("  +"), " ");
    result.replace(QRegularExpression(" \n"), "\n");
    result.replace(QRegularExpression("\n "), "\n");

    return result;
}

QString process(const QString &text, const Options &opts)
{
    if (text.isEmpty()) {
        return text;
    }

    QString result = text;

    // Step 1: Capitalize and punctuate.
    result = capitalizeAndPunctuate(result);

    // Step 2: Process correction commands (before text commands so
    // corrections operate on the original text).
    if (opts.correctionEnabled) {
        result = processCorrections(result);
    }

    // Step 3: Process text formatting commands.
    if (opts.commandsEnabled) {
        result = processCommands(result);
    }

    // Step 4: Emoji commands.
    if (opts.emojiEnabled) {
        for (const auto &e : kEmoji) {
            applyWholePhrase(result, e.first, e.second);
        }
    }

    // Step 5: User-defined voice commands (phrase -> text).
    for (const auto &cmd : opts.userCommands) {
        applyWholePhrase(result, cmd.first, cmd.second);
    }

    // Step 6: Date/time commands.
    if (opts.dateTimeEnabled) {
        const QString today = QDate::currentDate().toString(QStringLiteral("MMMM d, yyyy"));
        const QString time = QTime::currentTime().toString(QStringLiteral("h:mm AP"));
        applyWholePhrase(result, QStringLiteral("insert date"), today);
        applyWholePhrase(result, QStringLiteral("today's date"), today);
        applyWholePhrase(result, QStringLiteral("insert time"), time);
        applyWholePhrase(result, QStringLiteral("current time"), time);
        applyWholePhrase(result, QStringLiteral("insert timestamp"),
                         QDateTime::currentDateTime().toString(QStringLiteral("yyyy-MM-dd HH:mm:ss")));
    }

    // Step 7: Doubled-word cleanup.
    if (opts.fixDoubledWords) {
        result = fixDoubled(result);
    }

    // Step 8: Output case format.
    if (opts.outputFormat == QLatin1String("title")) {
        result = titleCase(result);
    } else if (opts.outputFormat == QLatin1String("upper")) {
        result = result.toUpper();
    } else if (opts.outputFormat == QLatin1String("lower")) {
        result = result.toLower();
    } else {
        result = sentenceCase(result);
    }

    // Step 9: User word replacements (word -> text), applied last so they
    // win over anything above.
    for (const auto &r : opts.userReplacements) {
        applyWholePhrase(result, r.first, r.second);
    }

    // Final cleanup: trim horizontal whitespace only (never newlines, which
    // may have been inserted by "new paragraph"/"new line" commands).
    result.replace(QRegularExpression("^[ \\t]+"), QString());
    result.replace(QRegularExpression("[ \\t]+$"), QString());
    result.replace(QRegularExpression("[ \\t]+"), QStringLiteral(" "));

    return result;
}

} // namespace TextProcessor
