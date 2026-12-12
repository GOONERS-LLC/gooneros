"""Regression: AT-SPI state constants must resolve on every distro pyatspi.

Ubuntu 26.04 ships a pyatspi that no longer exports STATE_DISABLED (the
AT-SPI2 spec has no DISABLED state; the alias is STATE_ENABLED). If any
STATE_* name is left missing, ``nova_overlay.capture`` fails to import and
the overlay host dies at login. These tests fake the distro environment so
the fallback logic is exercised without a real AT-SPI bus.
"""

from __future__ import annotations

import sys
import types

import pytest

# A pyatspi that omits STATE_DISABLED, mirroring Ubuntu 26.04.
_STATES_PRESENT = {
    "STATE_ACTIVE": 0x4,
    "STATE_CHECKED": 0x800000,
    "STATE_EDITABLE": 0x10000,
    "STATE_ENABLED": 0x80,
    "STATE_FOCUSABLE": 0x8,
    "STATE_FOCUSED": 0x10,
    "STATE_HORIZONTALLY_OFFSCREEN": 0x8000,
    "STATE_ICONIFIED": 0x40,
    "STATE_INDETERMINATE": 0x1000000,
    "STATE_SELECTED": 0x20,
    "STATE_TOGGLE_PRESSED": 0x200000,
    "STATE_VERTICALLY_OFFSCREEN": 0x10000,
    "STATE_VISIBLE": 0x2,
}
# The GI enum the fallback derives missing constants from.
_GI_STATE_TYPE = types.SimpleNamespace(ENABLED=0x80)


def _inject_pyatspi(available: bool, gi_importable: bool):
    """Replaces pyatspi/gi in sys.modules; returns the previous entries."""
    saved = {}
    for name in ("pyatspi", "gi", "gi.repository"):
        saved[name] = sys.modules.pop(name, None)

    if available:
        pyatspi = types.ModuleType("pyatspi")
        pyatspi.Registry = types.SimpleNamespace(
            getDesktop=staticmethod(lambda _index=0: (_ for _ in ()).throw(RuntimeError("no desktop")))
        )
        for name, value in _STATES_PRESENT.items():
            setattr(pyatspi, name, value)
        sys.modules["pyatspi"] = pyatspi
    else:
        # None marker: `import pyatspi` raises ImportError deterministically.
        sys.modules["pyatspi"] = None

    if gi_importable:
        gi = types.ModuleType("gi")
        gi.require_version = lambda _api, _version: None
        repository = types.ModuleType("gi.repository")
        repository.Atspi = types.SimpleNamespace(StateType=_GI_STATE_TYPE)
        gi.repository = repository
        sys.modules["gi"] = gi
        sys.modules["gi.repository"] = repository
    else:
        # A None marker makes `import gi` raise ImportError deterministically,
        # even when real pyatspi/gi are installed on the test host.
        sys.modules["gi"] = None
    return saved


@pytest.fixture()
def fake_env():
    saved = _inject_pyatspi(available=True, gi_importable=True)
    for name in ("nova_overlay.capture", "nova_overlay.capture.atspi"):
        sys.modules.pop(name, None)
    yield
    for name in ("pyatspi", "gi", "gi.repository"):
        if saved[name] is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = saved[name]
    for name in ("nova_overlay.capture", "nova_overlay.capture.atspi"):
        sys.modules.pop(name, None)


class _StateSet:
    def __init__(self, present: set):
        self._present = set(present)

    def contains(self, state) -> bool:
        return state in self._present


class _Acc:
    name = "Label"

    def __init__(self, disabled: bool):
        # 0x2 = VISIBLE, 0x80 = ENABLED. AT-SPI marks disabled controls by
        # *missing* the ENABLED state, so a disabled control has {0x2} only.
        self._states = {0x2} if disabled else {0x2, 0x80}

    def getRoleName(self):  # noqa: N802
        return "label"

    def getAttributes(self):  # noqa: N802
        return {}

    def getState(self):  # noqa: N802
        return _StateSet(self._states)

    def getChildCount(self):  # noqa: N802
        return 0

    def getText(self, _start, _end):  # noqa: N802
        return "hello"


def test_missing_state_disabled_is_filled_from_gi(fake_env):
    import nova_overlay.capture as capture

    for name in (
        "STATE_ACTIVE",
        "STATE_CHECKED",
        "STATE_DISABLED",
        "STATE_EDITABLE",
        "STATE_ENABLED",
        "STATE_FOCUSABLE",
        "STATE_FOCUSED",
        "STATE_HORIZONTALLY_OFFSCREEN",
        "STATE_ICONIFIED",
        "STATE_INDETERMINATE",
        "STATE_SELECTED",
        "STATE_TOGGLE_PRESSED",
        "STATE_VERTICALLY_OFFSCREEN",
        "STATE_VISIBLE",
    ):
        assert getattr(capture, name) is not None, name

    assert capture.STATE_DISABLED == _GI_STATE_TYPE.ENABLED
    assert capture.pyatspi.STATE_DISABLED == _GI_STATE_TYPE.ENABLED
    assert capture.STATE_ENABLED == 0x80


def test_disabled_state_marks_node_not_enabled(fake_env):
    from nova_overlay.capture import atspi

    node = atspi.read_node(_Acc(disabled=True))
    assert node.is_enabled is False
    assert node.value == "hello"
    assert node.name == "Label"

    node = atspi.read_node(_Acc(disabled=False))
    assert node.is_enabled is True


def test_import_without_any_bindings_is_safe(fake_env):
    saved = _inject_pyatspi(available=False, gi_importable=False)
    try:
        import nova_overlay.capture as capture
        from nova_overlay.capture import atspi

        assert capture._ATSPI_AVAILABLE is False
        assert capture.Registry is not None
        node = atspi.read_node(_Acc(disabled=False))
        assert node.is_enabled is True
        assert node.name == "Label"
    finally:
        for name in ("pyatspi", "gi", "gi.repository"):
            if saved[name] is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved[name]
