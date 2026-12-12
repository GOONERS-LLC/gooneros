#pragma once

#include <QString>

// Screen-reader announcements. Announces text through the active
// accessibility bridge (NVDA/JAWS/Narrator on Windows, ORCA on Linux);
// when no screen reader is attached this quietly does nothing, matching
// the original app's behaviour.
namespace Speech {

void announce(const QString &text);
void announceAlert(const QString &text);

} // namespace Speech
