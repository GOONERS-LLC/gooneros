"""AT-SPI capture service, the Linux counterpart of the UIA capture pipeline.

Reads a focused application's accessibility tree into the neutral RawNode
model. One pipeline is used for both desktop apps and WebKitGTK-hosted
websites, because WebKit exposes its DOM through the same AT-SPI interface.
All property reads are defensive: a stale or dying accessible must never
crash the overlay.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from typing import Callable, Optional

from ..diag import log
from ..model import RawNode
from . import pyatspi

# AT-SPI role names → the UIA-style control type names the normalizer knows.
_ROLE_MAP = {
    "push button": "Button",
    "toggle button": "Button",
    "check box": "CheckBox",
    "radio button": "RadioButton",
    "text entry": "Edit",
    "password text": "Edit",
    "combo box": "ComboBox",
    "slider": "Slider",
    "spin button": "Spinner",
    "page tab": "TabItem",
    "menu item": "MenuItem",
    "tree item": "TreeItem",
    "link": "Link",
    "heading": "Heading",
    "document frame": "Document",
    "document web": "Document",
    "document presentation": "Document",
    "document text": "Document",
    "document email": "Document",
    "document graphics": "Document",
    "list": "List",
    "list item": "ListItem",
    "table": "Table",
    "table cell": "DataItem",
    "column header": "HeaderItem",
    "row header": "HeaderItem",
    "status bar": "StatusBar",
    "progress bar": "ProgressBar",
    "label": "Text",
    "text": "Text",
    "static": "Text",
    "panel": "Pane",
    "window": "Window",
    "dialog": "Window",
    "alert": "Pane",
    "frame": "Pane",
    "group": "Group",
    "menu": "Menu",
    "menu bar": "MenuBar",
    "tool bar": "ToolBar",
    "scroll bar": "ScrollBar",
    "scroll pane": "Pane",
    "viewport": "Pane",
    "split pane": "SplitContainer",
    "tool tip": "ToolTip",
    "form": "Group",
    "calendar": "Calendar",
    "tree": "Tree",
    "tree table": "Tree",
    "canvas": "Pane",
    "icon": "Pane",
    "image": "Pane",
    "unknown": "Pane",
}

# Roles whose readable content comes from their text, not their name.
_TEXT_ROLES = {"Text", "Edit", "ListItem"}

_EDITABLE_ROLES = {"Edit"}


def _clean_name(name: Optional[str]) -> str:
    if name is None:
        return ""
    return name.strip()


def _role_for(role_name: str) -> str:
    return _ROLE_MAP.get(role_name, "Pane")


def _has_state(acc, state) -> bool:
    try:
        return acc.getState().contains(state)
    except Exception:
        return False


def _is_hidden(acc) -> bool:
    """Neither showing nor visible. Web pages keep off-screen content VISIBLE,
    so scrolled-away text is still captured."""
    states = (pyatspi.STATE_SHOWING, pyatspi.STATE_VISIBLE)
    if any(st is None for st in states):
        return False
    return not _has_state(acc, states[0]) and not _has_state(acc, states[1])


def _attributes(acc) -> dict:
    try:
        attrs = acc.getAttributes()
        if attrs is None:
            return {}
        return dict(attrs)
    except Exception:
        return {}


def _read_text(acc) -> str:
    try:
        text = acc.getText(0, -1)
        if text is None:
            return ""
        return text
    except Exception:
        return ""


def _value_for(acc, control_type: str, role_name: str) -> str:
    if control_type in _TEXT_ROLES or control_type in _EDITABLE_ROLES:
        return _read_text(acc)
    if control_type == "ComboBox":
        return _read_text(acc)
    return ""


def read_node(acc) -> RawNode:
    """Walks an AT-SPI accessible into a neutral RawNode. Never raises."""
    role_name = ""
    try:
        role_name = acc.getRoleName()
    except Exception:
        pass
    control_type = _role_for(role_name)

    attrs = _attributes(acc)
    node = RawNode(role=control_type)
    node.name = _clean_name(acc.name)
    node.localized_role = role_name or control_type

    if control_type == "Edit":
        node.is_password = role_name == "password text"
        node.is_read_only = not _has_state(acc, pyatspi.STATE_EDITABLE)

    if role_name == "heading":
        try:
            node.heading_level = int(attrs.get("level", "1"))
        except (TypeError, ValueError):
            node.heading_level = 1

    node.automation_id = _clean_name(attrs.get("x-acc-id", attrs.get("display-label", "")))

    node.is_offscreen = _has_state(acc, pyatspi.STATE_HORIZONTALLY_OFFSCREEN) or _has_state(
        acc, pyatspi.STATE_VERTICALLY_OFFSCREEN
    )
    # AT-SPI has no DISABLED state: an object is disabled when ENABLED is
    # absent. STATE_ENABLED is always resolvable via capture/__init__ (from
    # pyatspi or the GI Atspi.StateType enum); when neither binding is
    # present we cannot tell, so assume the control is enabled.
    if pyatspi.STATE_ENABLED is not None:
        node.is_enabled = _has_state(acc, pyatspi.STATE_ENABLED)
    else:
        node.is_enabled = True
    node.is_keyboard_focusable = _has_state(acc, pyatspi.STATE_FOCUSABLE)
    node.is_selected = _has_state(acc, pyatspi.STATE_SELECTED)

    if _has_state(acc, pyatspi.STATE_CHECKED):
        node.toggle_state = "On"
    elif _has_state(acc, pyatspi.STATE_INDETERMINATE):
        node.toggle_state = "Indeterminate"
    elif control_type in ("CheckBox", "Button") and _has_state(acc, pyatspi.STATE_TOGGLE_PRESSED):
        node.toggle_state = "On"
    elif control_type == "CheckBox":
        node.toggle_state = "Off"

    node.value = _value_for(acc, control_type, role_name)
    if node.value == node.name:
        node.value = ""

    node.runtime_target = acc

    try:
        child_count = acc.getChildCount()
    except Exception:
        child_count = 0
    for i in range(child_count):
        try:
            child = acc[i]
        except Exception:
            continue
        if child is None:
            continue
        try:
            child_name = child.getRoleName()
        except Exception:
            child_name = ""
        if child_name == "unknown" and not child.name:
            continue
        if _is_hidden(child):
            # Hidden UI (e.g. GNOME Shell's unused "install updates" dialog with
            # its "Low battery power..." label) is not on screen: don't read it.
            continue
        node.children.append(read_node(child))

    return node


def _windows_of(app):
    """Yields top-level window-like accessibles of an application."""
    try:
        app_name = app.getRoleName()
    except Exception:
        app_name = ""
    roots = [app]
    # Some apps nest a single root child that holds the windows.
    try:
        if app.getChildCount() == 1 and app_name in ("unknown", "application"):
            child = app[0]
            if child is not None and child.getRoleName() in (
                "frame", "dialog", "window", "panel", "unknown", "desktop frame",
            ):
                roots.append(child)
    except Exception:
        pass
    for root in roots:
        try:
            count = root.getChildCount()
        except Exception:
            count = 0
        for i in range(count):
            try:
                child = root[i]
            except Exception:
                continue
            if child is None:
                continue
            try:
                rn = child.getRoleName()
            except Exception:
                rn = ""
            if rn in ("frame", "dialog", "window", "alert", "desktop frame"):
                yield child


def find_focused_window() -> Optional[object]:
    """Returns the AT-SPI window accessible that currently has keyboard focus."""
    try:
        desktop = pyatspi.Registry.getDesktop(0)
    except Exception:
        return None
    focused: list = []
    actives: list = []
    try:
        for app in desktop:
            if app is None:
                continue
            for window in _windows_of(app):
                if window is None:
                    continue
                try:
                    if _has_state(window, pyatspi.STATE_FOCUSED):
                        focused.append(window)
                    elif _has_state(window, pyatspi.STATE_ACTIVE):
                        actives.append(window)
                except Exception:
                    pass
    except Exception:
        pass
    if focused:
        return focused[-1]
    if actives:
        return actives[-1]
    # Fall back to the first application with a visible window.
    try:
        for app in desktop:
            for window in _windows_of(app):
                if window is not None and not _has_state(window, pyatspi.STATE_ICONIFIED):
                    return window
    except Exception:
        pass
    return None


def capture_focused_window(own_app_names: Optional[set] = None) -> RawNode:
    """Captures the focused window's tree into a RawNode (root = window)."""
    own_app_names = own_app_names or set()
    try:
        desktop = pyatspi.Registry.getDesktop(0)
    except Exception as ex:
        raise RuntimeError(f"No AT-SPI desktop available: {ex}") from ex

    best = None
    try:
        for app in desktop:
            if app is None:
                continue
            app_name = ""
            try:
                app_name = app.name or ""
            except Exception:
                pass
            if app_name and app_name.lower() in own_app_names:
                continue
            for window in _windows_of(app):
                if window is None:
                    continue
                if _has_state(window, pyatspi.STATE_FOCUSED):
                    best = window
                    break
                if best is None and _has_state(window, pyatspi.STATE_ACTIVE):
                    best = window
            if best is not None:
                break
    except Exception:
        pass
    if best is None:
        best = find_focused_window()
    if best is None:
        raise RuntimeError("No focused window found on the AT-SPI desktop.")

    root = read_node(best)
    if not root.name:
        try:
            root.name = best.parent.name or ""
        except Exception:
            pass
    return root


def activate_target(target) -> bool:
    """Activates a captured control via AT-SPI actions; falls back to a click."""
    try:
        action = target.getAction()
        action_count = action.getNActions()
        preferred = ("press", "click", "activate", "toggle", "jump")
        for name in preferred:
            for i in range(action_count):
                try:
                    desc = action.getDescription(i)
                    act_name = action.getName(i) or ""
                except Exception:
                    continue
                if name in (act_name.lower(), desc.lower()):
                    try:
                        action.doAction(i)
                        log(f"activated via action {act_name}")
                        return True
                    except Exception:
                        continue
    except Exception:
        pass
    return _click_target(target)


def _click_target(target) -> bool:
    """Fallback: click the control's screen location with xdotool."""
    if not shutil.which("xdotool"):
        return False
    try:
        component = target.getComponent()
        extents = component.getExtents(0)
        cx = extents.x + extents.width // 2
        cy = extents.y + extents.height // 2
        if extents.width <= 0 or extents.height <= 0:
            return False
        subprocess.run(
            ["xdotool", "mousemove", str(int(cx)), str(int(cy)), "click", "1"],
            timeout=3.0,
        )
        log(f"clicked fallback at {cx},{cy}")
        return True
    except Exception:
        return False


def set_editable_text(target, value: str) -> bool:
    """Sets the value of an editable text control via AT-SPI."""
    try:
        editable = target.getEditableText()
        editable.setTextContents(value)
        return True
    except Exception:
        return False


def wait_for_desktop(timeout: float = 10.0) -> bool:
    """Blocks until the AT-SPI desktop is reachable, for startup ordering."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            desktop = pyatspi.Registry.getDesktop(0)
            list(desktop)
            return True
        except Exception:
            time.sleep(0.25)
    return False


_WEB_ROLES = {"document frame", "document web", "document presentation", "document text"}


def capture_webview_document(own_app_names: Optional[set] = None, timeout: float = 6.0) -> Optional[RawNode]:
    """Captures the WebKit document inside our own app's AT-SPI subtree.

    WebKitGTK registers its web process on the accessibility bus; the
    document node appears under the hosting application's tree. Returns the
    RawNode of the first web document found, or None.
    """
    own_app_names = own_app_names or set()
    deadline = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < deadline:
        try:
            desktop = pyatspi.Registry.getDesktop(0)
            for app in desktop:
                if app is None:
                    continue
                app_name = ""
                try:
                    app_name = app.name or ""
                except Exception:
                    pass
                if app_name and app_name.lower() not in own_app_names and app_name.lower() not in ("", "unknown"):
                    continue
                found = _find_web_document(app)
                if found is not None:
                    node = read_node(found)
                    if not node.name:
                        try:
                            node.name = found.parent.name or ""
                        except Exception:
                            pass
                    return node
        except Exception as ex:
            last_error = ex
        time.sleep(0.4)
    log(f"webview document not found within {timeout}s: {last_error}")
    return None


def _find_web_document(acc, depth: int = 0):
    """Depth-first search for a web document node; None when absent."""
    if depth > 12:
        return None
    try:
        role = acc.getRoleName()
    except Exception:
        return None
    if role in _WEB_ROLES:
        return acc
    try:
        count = acc.getChildCount()
    except Exception:
        return None
    for i in range(count):
        try:
            child = acc[i]
        except Exception:
            continue
        if child is None:
            continue
        found = _find_web_document(child, depth + 1)
        if found is not None:
            return found
    return None
