#include "speech/Speech.h"

#include <QAccessible>
#include <QCoreApplication>
#include <QDebug>

#if QT_VERSION >= QT_VERSION_CHECK(6, 5, 0)
#include <QAccessibleAnnouncementEvent>
#endif

namespace Speech {

#if QT_VERSION >= QT_VERSION_CHECK(6, 5, 0)

void announceWithPoliteness(const QString &text,
                            QAccessible::AnnouncementPoliteness politeness)
{
    if (text.isEmpty()) {
        return;
    }
    if (!QAccessible::isActive()) {
        // No screen reader bridge attached; stay silent like the original.
        qInfo("Announcement skipped (no accessibility bridge): %s",
              qUtf8Printable(text));
        return;
    }
    QAccessibleAnnouncementEvent event(QCoreApplication::instance(), text);
    event.setPoliteness(politeness);
    QAccessible::updateAccessibility(&event);
}

void announce(const QString &text)
{
    announceWithPoliteness(text, QAccessible::AnnouncementPoliteness::Polite);
}

void announceAlert(const QString &text)
{
    announceWithPoliteness(text, QAccessible::AnnouncementPoliteness::Assertive);
}

#else

void announceWithPoliteness(const QString &text, int politeness)
{
    // Qt < 6.5 has no announcement event; log only.
    Q_UNUSED(politeness);
    qInfo("Announcement (Qt < 6.5 has no bridge event): %s",
          qUtf8Printable(text));
}

void announce(const QString &text)
{
    announceWithPoliteness(text, 0);
}

void announceAlert(const QString &text)
{
    announceWithPoliteness(text, 1);
}

#endif

} // namespace Speech
