#pragma once

#include <QString>

// Launch-at-login management. On Windows this manages the HKCU
// "Run" registry value (also cleaning up the legacy Whisperpad value),
// on Linux it writes a desktop entry under ~/.config/autostart.
namespace Autostart {

bool isEnabled();
// Returns an empty string on success, else a user-facing error.
QString setEnabled(bool enable);

// Removes any leftover autostart entry from the previous app name.
void cleanupLegacy();

// Full command line used to start the app.
QString launchCommand();

} // namespace Autostart
