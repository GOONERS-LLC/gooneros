#pragma once

#include <QIcon>

// Application and tray icons. The original Whisperpad icon is embedded
// as a resource; the tray glyph is repainted in the theme colours so it
// stays visible on both dark and light trays.
namespace Icons {

QIcon appIcon();
QIcon trayIcon(bool recording);
QIcon recordButtonIcon(bool recording);

} // namespace Icons
