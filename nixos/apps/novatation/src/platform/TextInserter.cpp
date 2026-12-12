#include "platform/TextInserter.h"

#include <QClipboard>
#include <QDebug>
#include <QGuiApplication>
#include <QMimeData>
#include <QThread>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

#ifdef Q_OS_UNIX
#include <X11/Xlib.h>
#include <X11/keysym.h>
#include <X11/extensions/XTest.h>
#endif

namespace {

// The dictation hotkey is usually still physically held when recording
// stops; make sure no modifier key is down so Ctrl+V / typing lands
// cleanly in the target application.
void releaseModifiers()
{
#ifdef Q_OS_WIN
    keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0);
    keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0);
    keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0);
    keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0);
    keybd_event(VK_RWIN, 0, KEYEVENTF_KEYUP, 0);
#elif defined(Q_OS_UNIX)
    Display *dpy = XOpenDisplay(nullptr);
    if (!dpy) {
        return;
    }
    const KeyCode kc = XKeysymToKeycode(dpy, XK_Control_L);
    if (kc) {
        XTestFakeKeyEvent(dpy, kc, False, CurrentTime);
    }
    XFlush(dpy);
    XCloseDisplay(dpy);
#endif
}

} // namespace

TextInserter::TextInserter(QObject *parent)
    : QObject(parent)
{
}

bool TextInserter::sendCtrlV()
{
#ifdef Q_OS_WIN
    INPUT inputs[4] = {};
    inputs[0].type = INPUT_KEYBOARD;
    inputs[0].ki.wVk = VK_CONTROL;
    inputs[1].type = INPUT_KEYBOARD;
    inputs[1].ki.wVk = 'V';
    inputs[2].type = INPUT_KEYBOARD;
    inputs[2].ki.wVk = 'V';
    inputs[2].ki.dwFlags = KEYEVENTF_KEYUP;
    inputs[3].type = INPUT_KEYBOARD;
    inputs[3].ki.wVk = VK_CONTROL;
    inputs[3].ki.dwFlags = KEYEVENTF_KEYUP;
    return SendInput(4, inputs, sizeof(INPUT)) == 4;
#elif defined(Q_OS_UNIX)
    Display *dpy = XOpenDisplay(nullptr);
    if (!dpy) {
        return false;
    }
    const KeyCode ctrl = XKeysymToKeycode(dpy, XK_Control_L);
    const KeyCode v = XKeysymToKeycode(dpy, XK_v);
    if (ctrl && v) {
        XTestFakeKeyEvent(dpy, ctrl, True, CurrentTime);
        XTestFakeKeyEvent(dpy, v, True, CurrentTime);
        XTestFakeKeyEvent(dpy, v, False, CurrentTime);
        XTestFakeKeyEvent(dpy, ctrl, False, CurrentTime);
    }
    XFlush(dpy);
    XCloseDisplay(dpy);
    return true;
#endif
}

bool TextInserter::sendCtrlZ()
{
    releaseModifiers();
#ifdef Q_OS_WIN
    INPUT inputs[4] = {};
    inputs[0].type = INPUT_KEYBOARD;
    inputs[0].ki.wVk = VK_CONTROL;
    inputs[1].type = INPUT_KEYBOARD;
    inputs[1].ki.wVk = 'Z';
    inputs[2].type = INPUT_KEYBOARD;
    inputs[2].ki.wVk = 'Z';
    inputs[2].ki.dwFlags = KEYEVENTF_KEYUP;
    inputs[3].type = INPUT_KEYBOARD;
    inputs[3].ki.wVk = VK_CONTROL;
    inputs[3].ki.dwFlags = KEYEVENTF_KEYUP;
    return SendInput(4, inputs, sizeof(INPUT)) == 4;
#elif defined(Q_OS_UNIX)
    Display *dpy = XOpenDisplay(nullptr);
    if (!dpy) {
        return false;
    }
    const KeyCode ctrl = XKeysymToKeycode(dpy, XK_Control_L);
    const KeyCode z = XKeysymToKeycode(dpy, XK_z);
    if (ctrl && z) {
        XTestFakeKeyEvent(dpy, ctrl, True, CurrentTime);
        XTestFakeKeyEvent(dpy, z, True, CurrentTime);
        XTestFakeKeyEvent(dpy, z, False, CurrentTime);
        XTestFakeKeyEvent(dpy, ctrl, False, CurrentTime);
    }
    XFlush(dpy);
    XCloseDisplay(dpy);
    return true;
#endif
}

void TextInserter::sendUndo()
{
    sendCtrlZ();
    QThread::msleep(80);
}

QString TextInserter::insertText(const QString &text)
{
    if (text.isEmpty()) {
        return {};
    }

    QGuiApplication::clipboard()->setText(text);
    releaseModifiers();
    QThread::msleep(200);

    if (!sendCtrlV()) {
        return QStringLiteral("The paste shortcut was blocked; switching to typing.");
    }

    // Give the target application a moment to consume the paste before
    // the old clipboard contents are put back.
    QThread::msleep(150);
    return {};
}

QString TextInserter::typeText(const QString &text)
{
    if (text.isEmpty()) {
        return {};
    }

    releaseModifiers();

#ifdef Q_OS_WIN
    // Translate each character through the current keyboard layout.
    std::wstring ws = text.toStdWString();
    for (size_t i = 0; i < ws.size(); ++i) {
        const wchar_t ch = ws[i];
        if (ch == L'\n' || ch == L'\r') {
            INPUT enter[2] = {};
            enter[0].type = INPUT_KEYBOARD;
            enter[0].ki.wVk = VK_RETURN;
            enter[1].type = INPUT_KEYBOARD;
            enter[1].ki.wVk = VK_RETURN;
            enter[1].ki.dwFlags = KEYEVENTF_KEYUP;
            SendInput(2, enter, sizeof(INPUT));
            QThread::msleep(10);
            continue;
        }
        const SHORT vkScan = VkKeyScanW(ch);
        if (vkScan == -1) {
            qWarning("No key mapping for U+%04X; skipping.", ch);
            continue;
        }
        const BYTE vk = static_cast<BYTE>(vkScan & 0xFF);
        const bool shift = (vkScan & 0x0100) != 0;
        const bool ctrl = (vkScan & 0x0200) != 0;
        const bool alt = (vkScan & 0x0400) != 0;

        INPUT keys[8] = {};
        int n = 0;
        auto down = [&keys, &n](WORD vk) {
            keys[n].type = INPUT_KEYBOARD;
            keys[n].ki.wVk = vk;
            ++n;
        };
        auto up = [&keys, &n](WORD vk) {
            keys[n].type = INPUT_KEYBOARD;
            keys[n].ki.wVk = vk;
            keys[n].ki.dwFlags = KEYEVENTF_KEYUP;
            ++n;
        };

        if (shift) { down(VK_SHIFT); }
        if (ctrl)  { down(VK_CONTROL); }
        if (alt)   { down(VK_MENU); }
        down(vk);
        up(vk);
        if (alt)   { up(VK_MENU); }
        if (ctrl)  { up(VK_CONTROL); }
        if (shift) { up(VK_SHIFT); }

        SendInput(n, keys, sizeof(INPUT));
        QThread::msleep(10);
    }
    return {};
#elif defined(Q_OS_UNIX)
    Display *dpy = XOpenDisplay(nullptr);
    if (!dpy) {
        return QStringLiteral("No X11 display for simulated typing.");
    }
    // Typing arbitrary text on X11 needs full keysym remapping; keep it
    // simple and honest: refuse rather than type garbage.
    XCloseDisplay(dpy);
    return QStringLiteral(
        "Simulated typing is not supported on this platform; use paste mode.");
#endif
}
