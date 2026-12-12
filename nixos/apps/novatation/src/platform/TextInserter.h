#pragma once

#include <QObject>
#include <QString>

// Inserts text into whatever application has focus. Primary strategy:
// copy the text to the clipboard, release any still-held modifier keys
// (the dictation hotkey itself), then send Ctrl+V and restore the old
// clipboard — exactly what the original app did. A keystroke-by-
// keystroke fallback exists for targets that refuse pasting.
class TextInserter : public QObject
{
    Q_OBJECT
public:
    explicit TextInserter(QObject *parent = nullptr);

    // Returns an empty string on success, else a user-facing error.
    QString insertText(const QString &text);

    // Simulates typing the text character by character.
    QString typeText(const QString &text);

    // Sends Ctrl+Z to undo the previous insertion.
    void sendUndo();

private:
    bool sendCtrlV();
    bool sendCtrlZ();
};
