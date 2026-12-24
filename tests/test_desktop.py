import logging
import os
import sys

import pytest

from dropcatch import desktop, frame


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


@pytest.fixture
def own_log(tmp_path, monkeypatch):
    """main() of the built app, with another copy already running, so it only sets up its log and stops."""
    before, level, opened, open_log = logging.root.handlers[:], logging.root.level, [], desktop.open_log
    monkeypatch.setattr(desktop, "opened", opened, raising=False)
    monkeypatch.setattr(desktop, "open_log", lambda: opened.append(open_log()) or opened[-1])
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(desktop, "ours", lambda port: True)
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe", "--background"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    yield tmp_path / "dropcatch.log"
    for f in opened:
        f.close()
    logging.root.handlers[:] = before
    logging.root.setLevel(level)


@pytest.mark.parametrize("output", ["none", "thrown away"])
def test_the_app_writes_its_log_however_it_was_started(own_log, monkeypatch, output):
    """A double-click gives it no output at all; the update helper one that goes nowhere."""
    with open(os.devnull, "w") as nowhere:
        monkeypatch.setattr(sys, "stdout", None if output == "none" else nowhere)
        desktop.main()
        logging.getLogger("dropcatch.test").warning("something happened")
    assert "WARNING dropcatch.test: something happened" in own_log.read_text(encoding="utf-8")


def test_a_long_log_is_put_aside_at_the_next_start(own_log, monkeypatch):
    monkeypatch.setattr(desktop, "LOG_MOST", 1000)
    own_log.write_text("short\n", encoding="utf-8")
    desktop.main()
    desktop.opened.pop().close()  # that copy has ended
    assert own_log.read_text(encoding="utf-8") == "short\n"  # goes on below what was there
    own_log.write_text("x" * 1001, encoding="utf-8")
    desktop.main()
    assert own_log.read_text(encoding="utf-8") == "" and own_log.with_name("dropcatch.old.log").stat().st_size == 1001


def test_a_new_version_that_cannot_start_asks_for_no_click(monkeypatch):
    said = []
    monkeypatch.setattr(desktop, "message_box", said.append)
    monkeypatch.setenv("DROPCATCH_UPDATED", "up")
    desktop.could_not_start()  # the update helper is waiting to put the old version back
    assert said == []
    monkeypatch.delenv("DROPCATCH_UPDATED")
    desktop.could_not_start()
    assert len(said) == 1 and "could not start" in said[0]


def test_no_app_window_off_windows():
    assert desktop.os.name == "nt" or desktop.has_app_window() is False


def test_a_new_version_opens_at_a_new_address():
    """Otherwise the window can show the page it kept from the version before."""
    from dropcatch import __version__, desktop
    assert desktop.page("http://127.0.0.1:3000/") == f"http://127.0.0.1:3000/?v={__version__}"


def test_title_bar_takes_the_page_colour(monkeypatch):
    calls = {}
    monkeypatch.setattr(frame.os, "name", "nt")
    monkeypatch.setattr(frame, "_dwm", lambda hwnd, a, v: calls.update({a: v}) is None)
    assert frame.paint(7, "#0b0a12")
    assert calls[20] == 1 and calls[35] == calls[34] == 0x120A0B  # Windows wants blue first
    assert frame.paint(7, "#f6f4fb") and calls[20] == 0
    assert not frame.paint(7, "red; x") and not frame.paint(7, None)


def test_title_bar_is_left_alone_outside_windows(monkeypatch):
    monkeypatch.setattr(frame.os, "name", "posix")
    assert not frame.paint(7, "#0b0a12") and not frame.remove_title_bar(7) and not frame.command(7, "close")
