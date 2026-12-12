"""Settings store tests."""

import json

from nova_overlay.settings import AppSettings, SettingsStore


def test_defaults(tmp_path):
    store = SettingsStore(tmp_path / "missing.json")
    settings = store.load()
    assert settings.font_size == 20
    assert settings.theme == "HighContrast"
    assert settings.opacity == 0.92
    assert settings.speak_on_capture is True


def test_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    settings = AppSettings(font_size=26, theme="Dark", opacity=0.8, hotkey="Ctrl+Alt+G")
    store.save(settings)

    loaded = store.load()
    assert loaded.font_size == 26
    assert loaded.theme == "Dark"
    assert loaded.opacity == 0.8
    assert loaded.hotkey == "Ctrl+Alt+G"


def test_unknown_keys_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"font_size": 24, "nonsense": True}))
    loaded = SettingsStore(path).load()
    assert loaded.font_size == 24


def test_corrupt_file_returns_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    loaded = SettingsStore(path).load()
    assert isinstance(loaded, AppSettings)
