#include "platform/Hotkey.h"

#include <QCoreApplication>
#include <QDebug>
#include <QKeySequence>
#include <QTimer>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

// X11 headers must come after Qt headers: they define macros (None,
// Status, Bool, ...) that break Qt headers if included first.
#ifdef Q_OS_UNIX
#include <X11/Xlib.h>
#include <X11/keysym.h>
#endif

namespace {

// Modifier tokens recognised in a hotkey spec, in canonical order.
const struct {
    const char *name;
    int value;
} kModifiers[] = {
#ifdef Q_OS_WIN
    { "ctrl", MOD_CONTROL },
    { "control", MOD_CONTROL },
    { "shift", MOD_SHIFT },
    { "alt", MOD_ALT },
    { "win", MOD_WIN },
    { "meta", MOD_WIN },
    { "super", MOD_WIN },
#else
    { "ctrl", ControlMask },
    { "control", ControlMask },
    { "shift", ShiftMask },
    { "alt", Mod1Mask },
    { "win", Mod4Mask },
    { "meta", Mod4Mask },
    { "super", Mod4Mask },
#endif
};

struct KeyName {
    const char *name;
    int value;
};

// Named keys the parser understands beyond single letters and F-keys.
const KeyName kNamedKeys[] = {
    { "space", Qt::Key_Space },
    { "tab", Qt::Key_Tab },
    { "enter", Qt::Key_Return },
    { "return", Qt::Key_Return },
    { "esc", Qt::Key_Escape },
    { "escape", Qt::Key_Escape },
    { "home", Qt::Key_Home },
    { "end", Qt::Key_End },
    { "pgup", Qt::Key_PageUp },
    { "pageup", Qt::Key_PageUp },
    { "pgdn", Qt::Key_PageDown },
    { "pagedown", Qt::Key_PageDown },
    { "insert", Qt::Key_Insert },
    { "delete", Qt::Key_Delete },
    { "del", Qt::Key_Delete },
    { "up", Qt::Key_Up },
    { "down", Qt::Key_Down },
    { "left", Qt::Key_Left },
    { "right", Qt::Key_Right },
    { "backspace", Qt::Key_Backspace },
    { "minus", Qt::Key_Minus },
    { "hyphen", Qt::Key_Minus },
    { "plus", Qt::Key_Plus },
    { "equal", Qt::Key_Equal },
    { "comma", Qt::Key_Comma },
    { "period", Qt::Key_Period },
    { "dot", Qt::Key_Period },
    { "slash", Qt::Key_Slash },
    { "semicolon", Qt::Key_Semicolon },
    { "quote", Qt::Key_Apostrophe },
    { "apostrophe", Qt::Key_Apostrophe },
    { "bracketleft", Qt::Key_BracketLeft },
    { "bracketright", Qt::Key_BracketRight },
    { "backslash", Qt::Key_Backslash },
    { "backquote", Qt::Key_QuoteLeft },
    { "grave", Qt::Key_QuoteLeft },
};

} // namespace

bool HotkeyManager::parseSpec(const QString &spec, int &mods, int &key)
{
    mods = 0;
    key = 0;
    if (spec.trimmed().isEmpty()) {
        return false;
    }

    const QStringList parts = spec.trimmed().toLower().split(QLatin1Char('+'),
                                                             Qt::SkipEmptyParts);
    if (parts.isEmpty()) {
        return false;
    }

    for (int i = 0; i < parts.size() - 1; ++i) {
        const QString &part = parts.at(i);
        bool found = false;
        for (const auto &m : kModifiers) {
            if (part == QLatin1String(m.name)) {
                mods |= m.value;
                found = true;
                break;
            }
        }
        if (!found) {
            return false;
        }
    }

    const QString last = parts.constLast();

    // F1..F35
    if (last.size() > 1 && last.startsWith(QLatin1Char('f'))) {
        bool ok = false;
        const int num = last.mid(1).toInt(&ok);
        if (ok && num >= 1 && num <= 35) {
            key = Qt::Key_F1 + (num - 1);
            return true;
        }
    }

    // Single character: a-z, 0-9, or a punctuation character.
    if (last.size() == 1) {
        const QChar c = last.at(0);
        if (c.isLetter()) {
            key = Qt::Key_A + (c.toUpper().unicode() - QLatin1Char('A').unicode());
            return true;
        }
        if (c.isDigit()) {
            key = Qt::Key_0 + (c.unicode() - QLatin1Char('0').unicode());
            return true;
        }
        key = c.unicode();
        return true;
    }

    for (const auto &n : kNamedKeys) {
        if (last == QLatin1String(n.name)) {
            key = n.value;
            return true;
        }
    }

    return false;
}

#ifdef Q_OS_WIN

// Static counter for unique hotkey IDs across all instances.
UINT HotkeyManager::s_nextId = 0;

HotkeyManager::HotkeyManager(QObject *parent)
    : QObject(parent)
{
    qApp->installNativeEventFilter(this);
}

HotkeyManager::~HotkeyManager()
{
    qApp->removeNativeEventFilter(this);
    unregisterHotkey();
}

bool HotkeyManager::nativeEventFilter(const QByteArray &eventType, void *message,
                                      qintptr *result)
{
    Q_UNUSED(eventType);
    Q_UNUSED(result);
    MSG *msg = static_cast<MSG *>(message);
    if (msg && msg->message == WM_HOTKEY && msg->wParam == m_hotkeyId) {
        emit triggered();
        return true;
    }
    return false;
}

QString HotkeyManager::registerHotkey(const QString &spec)
{
    unregisterHotkey();

    int mods = 0;
    int key = 0;
    if (!parseSpec(spec, mods, key)) {
        return QStringLiteral("Invalid hotkey: %1").arg(spec);
    }

    UINT vk = 0;
    if (key >= Qt::Key_F1 && key <= Qt::Key_F35) {
        vk = VK_F1 + (key - Qt::Key_F1);
    } else if (key >= Qt::Key_A && key <= Qt::Key_Z) {
        vk = 'A' + (key - Qt::Key_A);
    } else if (key >= Qt::Key_0 && key <= Qt::Key_9) {
        vk = '0' + (key - Qt::Key_0);
    } else {
        switch (key) {
        case Qt::Key_Space:     vk = VK_SPACE;       break;
        case Qt::Key_Return:    vk = VK_RETURN;      break;
        case Qt::Key_Tab:       vk = VK_TAB;         break;
        case Qt::Key_Escape:    vk = VK_ESCAPE;      break;
        case Qt::Key_Home:      vk = VK_HOME;        break;
        case Qt::Key_End:       vk = VK_END;         break;
        case Qt::Key_PageUp:    vk = VK_PRIOR;       break;
        case Qt::Key_PageDown:  vk = VK_NEXT;        break;
        case Qt::Key_Insert:    vk = VK_INSERT;      break;
        case Qt::Key_Delete:    vk = VK_DELETE;      break;
        case Qt::Key_Up:        vk = VK_UP;          break;
        case Qt::Key_Down:      vk = VK_DOWN;        break;
        case Qt::Key_Left:      vk = VK_LEFT;        break;
        case Qt::Key_Right:     vk = VK_RIGHT;       break;
        case Qt::Key_Backspace: vk = VK_BACK;        break;
        case Qt::Key_Comma:     vk = VK_OEM_COMMA;   break;
        case Qt::Key_Period:    vk = VK_OEM_PERIOD;  break;
        case Qt::Key_Minus:     vk = VK_OEM_MINUS;   break;
        case Qt::Key_Plus:      vk = VK_OEM_PLUS;    break;
        case Qt::Key_Slash:     vk = VK_OEM_2;       break;
        case Qt::Key_Semicolon: vk = VK_OEM_1;       break;
        case Qt::Key_Apostrophe: vk = VK_OEM_7;      break;
        case Qt::Key_QuoteLeft: vk = VK_OEM_3;       break;
        case Qt::Key_BracketLeft: vk = VK_OEM_4;     break;
        case Qt::Key_BracketRight: vk = VK_OEM_6;    break;
        case Qt::Key_Backslash: vk = VK_OEM_5;       break;
        default: break;
        }
    }
    if (vk == 0) {
        return QStringLiteral("Unsupported key in hotkey: %1").arg(spec);
    }

    // MOD_NOREPEAT keeps the hotkey from auto-repeating while held.
    const UINT id = ++s_nextId;
    if (RegisterHotKey(nullptr, id, mods | MOD_NOREPEAT, vk)) {
        m_hotkeyId = id;
        m_spec = spec;
        qInfo("Registered hotkey: %s (id=%u)", qUtf8Printable(spec), id);
        return {};
    }
    return QStringLiteral("Failed to register hotkey: %1").arg(spec);
}

void HotkeyManager::unregisterHotkey()
{
    if (m_hotkeyId != 0) {
        UnregisterHotKey(nullptr, m_hotkeyId);
        m_hotkeyId = 0;
    }
    m_spec.clear();
}

#elif defined(Q_OS_UNIX)

// Shared X11 state across all HotkeyManager instances.
namespace {
Display *g_display = nullptr;
QTimer *g_pollTimer = nullptr;

struct HotkeyEntry {
    HotkeyManager *manager;
    unsigned long keyCode;
    unsigned int grabMods;
};
QList<HotkeyEntry> g_hotkeys;

void pollXEvents()
{
    if (!g_display || g_hotkeys.isEmpty()) {
        return;
    }
    XEvent ev;
    while (XPending(g_display)) {
        XNextEvent(g_display, &ev);
        if (ev.type == KeyPress) {
            for (const HotkeyEntry &entry : std::as_const(g_hotkeys)) {
                if (ev.xkey.keycode == entry.keyCode) {
                    emit entry.manager->triggered();
                }
            }
        }
    }
}
} // namespace

HotkeyManager::HotkeyManager(QObject *parent)
    : QObject(parent)
{
    qApp->installNativeEventFilter(this);
}

HotkeyManager::~HotkeyManager()
{
    qApp->removeNativeEventFilter(this);
    unregisterHotkey();
}

bool HotkeyManager::nativeEventFilter(const QByteArray &eventType, void *message,
                                      qintptr *result)
{
    Q_UNUSED(eventType);
    Q_UNUSED(message);
    Q_UNUSED(result);
    return false;
}

QString HotkeyManager::registerHotkey(const QString &spec)
{
    unregisterHotkey();

    int mods = 0;
    int key = 0;
    if (!parseSpec(spec, mods, key)) {
        return QStringLiteral("Invalid hotkey: %1").arg(spec);
    }

    // X11 only; on Wayland there is no supported global grab here.
    if (!g_display) {
        g_display = XOpenDisplay(nullptr);
        if (!g_display) {
            return QStringLiteral(
                "Global hotkey unavailable: no X11 display found (Wayland sessions "
                "do not allow global shortcuts). The in-app shortcut still works.");
        }
    }

    KeySym sym = 0;
    if (key >= Qt::Key_F1 && key <= Qt::Key_F35) {
        sym = XK_F1 + (key - Qt::Key_F1);
    } else if (key >= Qt::Key_A && key <= Qt::Key_Z) {
        sym = XK_a + (key - Qt::Key_A);
    } else if (key >= Qt::Key_0 && key <= Qt::Key_9) {
        sym = XK_0 + (key - Qt::Key_0);
    } else {
        switch (key) {
        case Qt::Key_Space:      sym = XK_space;        break;
        case Qt::Key_Return:     sym = XK_Return;       break;
        case Qt::Key_Tab:        sym = XK_Tab;          break;
        case Qt::Key_Escape:     sym = XK_Escape;       break;
        case Qt::Key_Home:       sym = XK_Home;         break;
        case Qt::Key_End:        sym = XK_End;          break;
        case Qt::Key_PageUp:     sym = XK_Page_Up;      break;
        case Qt::Key_PageDown:   sym = XK_Page_Down;    break;
        case Qt::Key_Insert:     sym = XK_Insert;       break;
        case Qt::Key_Delete:     sym = XK_Delete;       break;
        case Qt::Key_Up:         sym = XK_Up;           break;
        case Qt::Key_Down:       sym = XK_Down;         break;
        case Qt::Key_Left:       sym = XK_Left;         break;
        case Qt::Key_Right:      sym = XK_Right;        break;
        case Qt::Key_Backspace:  sym = XK_BackSpace;    break;
        case Qt::Key_Comma:      sym = XK_comma;        break;
        case Qt::Key_Period:     sym = XK_period;       break;
        case Qt::Key_Minus:      sym = XK_minus;        break;
        case Qt::Key_Plus:       sym = XK_plus;         break;
        case Qt::Key_Slash:      sym = XK_slash;        break;
        case Qt::Key_Semicolon:  sym = XK_semicolon;    break;
        case Qt::Key_Apostrophe: sym = XK_apostrophe;   break;
        case Qt::Key_QuoteLeft:  sym = XK_quoteleft;    break;
        case Qt::Key_BracketLeft: sym = XK_bracketleft; break;
        case Qt::Key_BracketRight: sym = XK_bracketright; break;
        case Qt::Key_Backslash:  sym = XK_backslash;    break;
        default: break;
        }
    }
    if (sym == 0) {
        return QStringLiteral("Unsupported key in hotkey: %1").arg(spec);
    }

    m_keyCode = XKeysymToKeycode(g_display, sym);
    m_grabMods = static_cast<unsigned int>(mods);

    if (m_keyCode == 0) {
        return QStringLiteral("Failed to resolve keycode for: %1").arg(spec);
    }

    // Grab on the root window for every client. LockMask is included so
    // the hotkey still fires while Caps Lock is on.
    const Window root = DefaultRootWindow(g_display);
    if (XGrabKey(g_display, m_keyCode, m_grabMods, root, True, GrabModeAsync,
                 GrabModeAsync) != 0 ||
        XGrabKey(g_display, m_keyCode, m_grabMods | LockMask, root, True,
                 GrabModeAsync, GrabModeAsync) != 0) {
        return QStringLiteral("Failed to grab hotkey: %1 (is it already in use?)")
            .arg(spec);
    }
    XFlush(g_display);

    // Register this instance in the shared hotkey list.
    g_hotkeys.append({ this, m_keyCode, m_grabMods });

    // Start the poll timer if this is the first hotkey.
    if (!g_pollTimer) {
        g_pollTimer = new QTimer(nullptr);
        g_pollTimer->setInterval(40);
        QObject::connect(g_pollTimer, &QTimer::timeout, &pollXEvents);
        g_pollTimer->start();
    }

    m_spec = spec;
    qInfo("Registered hotkey: %s", qUtf8Printable(spec));
    return {};
}

void HotkeyManager::unregisterHotkey()
{
    if (g_display && m_keyCode != 0) {
        const Window root = DefaultRootWindow(g_display);
        XUngrabKey(g_display, m_keyCode, m_grabMods, root);
        XUngrabKey(g_display, m_keyCode, m_grabMods | LockMask, root);
        XFlush(g_display);
        m_keyCode = 0;
        m_grabMods = 0;
    }

    // Remove this instance from the shared hotkey list.
    for (auto it = g_hotkeys.begin(); it != g_hotkeys.end(); ++it) {
        if (it->manager == this) {
            g_hotkeys.erase(it);
            break;
        }
    }

    // Clean up the poll timer if no hotkeys remain.
    if (g_hotkeys.isEmpty() && g_pollTimer) {
        g_pollTimer->stop();
        g_pollTimer->deleteLater();
        g_pollTimer = nullptr;
    }

    m_spec.clear();
}

#endif
