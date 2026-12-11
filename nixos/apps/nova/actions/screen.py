"""Screen capture and mouse control for Nova's screen sharing mode (X11: maim and xdotool)."""

import subprocess


def _xdo(*args):
    subprocess.run(["xdotool", *[str(a) for a in args]], check=False)


def take_screenshot():
    """Capture the entire screen. Returns PNG bytes."""
    return subprocess.run(["maim", "--format=png"], capture_output=True, check=True).stdout


_BUTTONS = {"left": 1, "middle": 2, "right": 3}


def click_at(x, y, button="left"):
    x, y = int(x), int(y)
    button = str(button).lower()
    if button not in _BUTTONS:
        button = "left"
    _xdo("mousemove", x, y, "click", _BUTTONS[button])
    return f"Clicked {button} at ({x}, {y})"


def double_click_at(x, y):
    x, y = int(x), int(y)
    _xdo("mousemove", x, y, "click", "--repeat", 2, 1)
    return f"Double-clicked at ({x}, {y})"


def right_click_at(x, y):
    return click_at(x, y, "right")


def move_mouse(x, y):
    x, y = int(x), int(y)
    _xdo("mousemove", x, y)
    return f"Moved mouse to ({x}, {y})"


def scroll_screen(clicks, x=None, y=None):
    """Scroll the mouse wheel. Positive = up, negative = down."""
    clicks = int(clicks)
    if x is not None and y is not None:
        _xdo("mousemove", int(x), int(y))
    if clicks:
        _xdo("click", "--repeat", abs(clicks), 4 if clicks > 0 else 5)
    return f"Scrolled {'up' if clicks > 0 else 'down'} by {abs(clicks)}"


def drag_to(start_x, start_y, end_x, end_y):
    _xdo("mousemove", int(start_x), int(start_y), "mousedown", 1,
         "mousemove", "--sync", int(end_x), int(end_y), "mouseup", 1)
    return f"Dragged from ({start_x}, {start_y}) to ({end_x}, {end_y})"


def get_screen_size():
    out = subprocess.run(["xdotool", "getdisplaygeometry"], capture_output=True, text=True).stdout.split()
    return f"Screen size: {out[0]}x{out[1]}" if len(out) == 2 else "Couldn't read the screen size."


def get_mouse_position():
    out = subprocess.run(["xdotool", "getmouselocation", "--shell"], capture_output=True, text=True).stdout
    pos = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    return f"Mouse at ({pos.get('X')}, {pos.get('Y')})"
