import sys

from dropcatch import desktop


def test_portable_marker_keeps_data_beside_program(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "app_dir", lambda: tmp_path)
    (tmp_path / "portable.txt").write_text("x")
    assert desktop.data_dir() == tmp_path / "data"


def test_arguments_go_to_the_cli_with_the_app_database(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    seen = {}
    monkeypatch.setattr("dropcatch.cli.main", lambda argv: seen.setdefault("argv", argv))
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe", "list"])
    desktop.main()
    assert seen["argv"] == ["--db", str(tmp_path / "dropcatch.db"), "list"]


def test_cli_program_runs_the_cli_even_without_arguments(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    seen = {}
    monkeypatch.setattr("dropcatch.cli.main", lambda argv: seen.setdefault("argv", argv))
    monkeypatch.setattr(sys, "argv", [r"C:\DropCatch\dropcatch-cli.exe"])
    desktop.main()
    assert seen["argv"] == ["--db", str(tmp_path / "dropcatch.db")]


def test_no_browser_flag_is_not_passed_to_the_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(desktop, "ours", lambda port: True)  # pretend it's already running
    monkeypatch.setattr("dropcatch.cli.main", lambda argv: (_ for _ in ()).throw(AssertionError("cli called")))
    opened = []
    monkeypatch.setattr(desktop.webbrowser, "open", opened.append)
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe", "--no-browser"])
    desktop.main()
    assert opened == []
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe"])
    desktop.main()
    assert opened == [desktop.page("http://127.0.0.1:3000/")]


def test_second_start_brings_the_running_window_forward(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    assert desktop.ask_running_copy_to_show() is False  # nothing running yet
    shown = threading.Event()
    desktop.listen_for_show(shown.set)
    assert desktop.ask_running_copy_to_show() is True
    assert shown.wait(2)


def test_no_app_window_off_windows():
    assert desktop.os.name == "nt" or desktop.has_app_window() is False


def test_a_new_version_opens_at_a_new_address():
    """Otherwise the window can show the page it kept from the version before."""
    from dropcatch import __version__, desktop
    assert desktop.page("http://127.0.0.1:3000/") == f"http://127.0.0.1:3000/?v={__version__}"
