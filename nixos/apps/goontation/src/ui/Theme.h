#pragma once

#include <QColor>
#include <QString>

class QApplication;

// Catppuccin-inspired palettes for Goontation. The "mocha" palette is
// the default dark theme; "latte" is the light theme; "amoled" is pure
// black; "system" follows the OS light/dark preference at apply time.
namespace Theme {

struct Palette
{
    QColor bg;        // window background
    QColor surface;   // raised surface
    QColor surface2;  // borders / hover
    QColor text;      // primary text
    QColor subtext;   // secondary text
    QColor overlay;   // muted / disabled
    QColor accent;    // highlight color (user-configurable)
    QColor rule;      // pressed / scrollbar hover
    QColor red;       // destructive
    QColor green;     // success
    QColor yellow;    // warnings
    QColor lavender;  // secondary accent
};

const Palette &palette();

// Applies the Fusion style, the given theme ("dark"|"light"|"amoled"|
// "system") and accent color (hex like "#cba6f7"), then restyles.
void apply(QApplication &app, const QString &theme = QStringLiteral("dark"),
           const QString &accent = QStringLiteral("#cba6f7"));

} // namespace Theme
