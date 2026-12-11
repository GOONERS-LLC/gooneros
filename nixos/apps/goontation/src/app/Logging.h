#pragma once

#include <QString>

namespace Logging {

// Initializes file logging under <appdata>/logs/app.log with a console
// handler when one is attached. Call once in main().
void setup(const QString &logsDir, bool console);

} // namespace Logging
