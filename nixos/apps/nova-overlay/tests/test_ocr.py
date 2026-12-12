"""OCR capture helpers: Frostbite process detection and scan confidence."""

from nova_overlay.capture import ocr


def test_frostbite_exact_process_names():
    for name in ("bf2042", "bf1", "bfv", "bfm", "masseffect", "dragonage", "anthem"):
        assert ocr.is_frostbite_proc(name)
        assert ocr.is_frostbite_proc(name.upper())


def test_frostbite_prefix_process_names():
    for name in ("battlefield2042", "fifa24", "nhl25", "nba2k26", "starwarsbattlefront"):
        assert ocr.is_frostbite_proc(name)


def test_non_frostbite_process_names():
    for name in ("steam", "firefox", "Terraria", "", "  ", "battleship"):
        assert not ocr.is_frostbite_proc(name)


def test_game_scan_confidence():
    assert ocr.game_scan_confidence("bf2042") == 0.55
    assert ocr.game_scan_confidence("fifa25") == 0.55
    assert ocr.game_scan_confidence("steam") == 0.70
    assert ocr.game_scan_confidence("") == 0.70


def test_active_window_proc_name_absent_without_xdotool(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda _tool: None)
    assert ocr.active_window_proc_name() == ""
