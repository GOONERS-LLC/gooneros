"""AT-SPI access indirection.

The overlay prefers the distro's pyatspi package (installed as python3-pyatspi).
When it is missing, fall back to raw GObject-introspection bindings.
"""

from __future__ import annotations

import sys
import types

_ATSPI_AVAILABLE = False

_STATE_ATTRS = (
    "STATE_ACTIVE", "STATE_CHECKED", "STATE_DISABLED", "STATE_EDITABLE",
    "STATE_ENABLED", "STATE_FOCUSABLE", "STATE_FOCUSED", "STATE_HORIZONTALLY_OFFSCREEN",
    "STATE_ICONIFIED", "STATE_INDETERMINATE", "STATE_SELECTED",
    "STATE_TOGGLE_PRESSED", "STATE_VERTICALLY_OFFSCREEN", "STATE_VISIBLE", "STATE_SHOWING",
)

_STATE_ALIASES = {"STATE_DISABLED": "STATE_ENABLED"}


def _fill_state_constants() -> None:
    """Ensure every STATE_* constant resolves to a real state id.

    pyatspi versions differ in which legacy STATE_* names they export (for
    example Ubuntu 26.04 ships pyatspi without STATE_DISABLED).  Missing names
    are derived from the GI Atspi.StateType enum; STATE_DISABLED aliases
    STATE_ENABLED since the AT-SPI2 spec has no DISABLED state.
    """
    mod = sys.modules[__name__]
    gi_state_type = None
    for name in _STATE_ATTRS:
        if getattr(mod, name, None) is not None:
            continue
        if gi_state_type is None:
            try:
                import gi  # type: ignore
                gi.require_version("Atspi", "2.0")
                from gi.repository import Atspi  # type: ignore
                gi_state_type = Atspi.StateType
            except (ImportError, ValueError):
                return
        target = _STATE_ALIASES.get(name, name)
        target = target[len("STATE_"):]
        try:
            value = getattr(gi_state_type, target)
        except AttributeError:
            continue
        setattr(mod, name, value)

try:  # pragma: no cover - environment dependent
    import pyatspi  # type: ignore

    _ATSPI_AVAILABLE = True
    Registry = pyatspi.Registry
    for _name in _STATE_ATTRS:
        setattr(sys.modules[__name__], _name, getattr(pyatspi, _name, None))
except ImportError:  # pragma: no cover - environment dependent
    try:
        import gi  # type: ignore

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi  # type: ignore
    except (ImportError, ValueError):  # pragma: no cover - neither binding present

        class _StateSet:  # noqa: D401
            def contains(self, _state) -> bool:
                return False

        class _Registry:  # noqa: D401
            @staticmethod
            def getDesktop(_index=0):
                raise RuntimeError("AT-SPI bindings are not available on this system")

        Registry = _Registry()
        for _name in _STATE_ATTRS:
            setattr(sys.modules[__name__], _name, None)
    else:
        _ATSPI_AVAILABLE = True

    # Minimal pyatspi-compatible shim over the GI bindings.
    class _Accessible:  # noqa: D401
        def __init__(self, inner):
            self._inner = inner

        @property
        def name(self) -> str:
            try:
                return self._inner.get_name() or ""
            except Exception:
                return ""

        @property
        def parent(self):
            try:
                return _Accessible(self._inner.get_parent())
            except Exception:
                return None

        def getRoleName(self) -> str:  # noqa: N802
            try:
                return Atspi.Role._enum_values_nick[int(self._inner.get_role())]
            except Exception:
                return "unknown"

        def getAttributes(self):  # noqa: N802
            try:
                pairs = self._inner.get_attributes() or []
                return {k: v for k, v in pairs}
            except Exception:
                return {}

        def getChildCount(self) -> int:  # noqa: N802
            try:
                return self._inner.get_child_count()
            except Exception:
                return 0

        def __getitem__(self, index):
            child = self._inner.get_child_at_index(index)
            return _Accessible(child) if child is not None else None

        def getText(self, start, end):  # noqa: N802
            try:
                return self._inner.get_text(start, end)
            except Exception:
                return ""

        def getAction(self):  # noqa: N802
            return _Action(self._inner)

        def getComponent(self):  # noqa: N802
            return _Component(self._inner)

        def getEditableText(self):  # noqa: N802
            return _Editable(self._inner)

    class _StateSet:
        def contains(self, _state) -> bool:
            return False

    class _StateSetReal:
        def __init__(self, states):
            self._states = states

        def contains(self, state) -> bool:
            return bool(self._states & state)

    def _wrap_state_set(inner) -> _StateSet:
        if inner is None:
            return _StateSet()
        return _StateSetReal(inner)

    class _Action:
        def __init__(self, inner):
            self._inner = inner

        def getNActions(self) -> int:  # noqa: N802
            try:
                return self._inner.get_n_actions()
            except Exception:
                return 0

        def getName(self, i):  # noqa: N802
            try:
                return self._inner.get_action_name(i)
            except Exception:
                return ""

        def getDescription(self, i):  # noqa: N802
            try:
                return self._inner.get_action_description(i)
            except Exception:
                return ""

        def doAction(self, i):  # noqa: N802
            try:
                return self._inner.do_action(i)
            except Exception:
                return False

    class _Component:
        def __init__(self, inner):
            self._inner = inner

        def getExtents(self, _coord_type):  # noqa: N802
            try:
                return self._inner.get_extents(0)
            except Exception:
                return _Extents()

    class _Extents:
        x = y = width = height = 0

    class _Editable:
        def __init__(self, inner):
            self._inner = inner

        def setTextContents(self, value):  # noqa: N802
            try:
                self._inner.set_text_contents(value)
                return True
            except Exception:
                return False

    class _Desktop:
        def __init__(self, inner):
            self._inner = inner

        def __iter__(self):
            count = self._inner.get_child_count()
            for i in range(count):
                child = self._inner.get_child_at_index(i)
                if child is not None:
                    yield _Accessible(child)

    class _Registry:
        @staticmethod
        def getDesktop(_index=0):
            return _Desktop(Atspi.get_desktop(0))

    if _ATSPI_AVAILABLE:
        Registry = _Registry()
        _Accessible.getState = lambda self: _wrap_state_set(self._inner.get_state())

        # Rebind the shim's STATE_* on the _StateSetReal through module constants.
        for _name in _STATE_ATTRS:
            _target = _STATE_ALIASES.get(_name, _name)
            _target = _target[len("STATE_"):]
            setattr(sys.modules[__name__], _name, getattr(Atspi.StateType, _target, None))

# Fill any constants still missing (older/newer pyatspi export different sets).
_fill_state_constants()

# Expose a pyatspi-compatible namespace for the capture services.
_pyatspi_shim = types.ModuleType("goon_overlay.capture.pyatspi")
_pyatspi_shim.Registry = Registry
for _name in _STATE_ATTRS:
    setattr(_pyatspi_shim, _name, globals()[_name])
pyatspi = _pyatspi_shim
