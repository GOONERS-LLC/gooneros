#pragma once

#include <QAbstractNativeEventFilter>
#include <QObject>
#include <QString>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

class QTimer;

// Global hotkey registration. On Windows this uses RegisterHotKey and
// listens for WM_HOTKEY through a native event filter; on X11 it opens
// its own Xlib connection, grabs the key on the root window and polls
// for the KeyPress events. On Wayland there is no supported global
// grab without the desktop portal, so registration reports failure and
// the app falls back to an in-app shortcut.
//
// Multiple HotkeyManager instances can coexist (e.g. one for dictation
// and one for window toggle); each gets a unique registration ID.
class HotkeyManager : public QObject, public QAbstractNativeEventFilter
{
    Q_OBJECT
public:
    explicit HotkeyManager(QObject *parent = nullptr);
    ~HotkeyManager() override;

    // Returns an empty string on success, else a user-facing error.
    QString registerHotkey(const QString &spec);
    void unregisterHotkey();

    // Parses "ctrl+shift+d", "f9", "ctrl+alt+space", ... into (mods, key)
    // where mods is platform-dependent. Public so the settings dialog can
    // validate input before saving.
    static bool parseSpec(const QString &spec, int &mods, int &key);

signals:
    void triggered();

private:
    bool nativeEventFilter(const QByteArray &eventType, void *message,
                           qintptr *result) override;

    QString m_spec;
    // Platform-specific registration handle.
#ifdef Q_OS_WIN
    UINT m_hotkeyId = 0;
    static UINT s_nextId;
#elif defined(Q_OS_UNIX)
    unsigned long m_keyCode = 0;
    unsigned int m_grabMods = 0;
#endif
};
