import logging
import os
import sys
import threading
import time
import types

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


# ---------------------------------------------------------------- one copy at a time
@pytest.fixture
def home(tmp_path, monkeypatch):
    """A data folder, and a port that belongs to it but is somebody else's now."""
    monkeypatch.setattr(desktop, "data_dir", lambda: tmp_path)
    place = desktop.hold(0)
    port = place.getsockname()[1]
    (tmp_path / "port.txt").write_text(str(port))
    yield types.SimpleNamespace(dir=tmp_path, port=port, place=place)
    place.close()


@pytest.fixture
def started(monkeypatch):
    """main() up to the point where the app itself would start: the ports it chose."""
    got = []
    monkeypatch.setattr(desktop, "Console", lambda db, place: got.append(place.getsockname()[1]) or place.close() or (_ for _ in ()).throw(SystemExit))
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: got.append(url))
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe"])
    return got


def test_no_browser_flag_is_not_passed_to_the_cli(home, started, monkeypatch):
    monkeypatch.setattr(desktop, "ours", lambda port: True)  # an old version runs already: it can't be asked for its window
    monkeypatch.setattr("dropcatch.cli.main", lambda argv: (_ for _ in ()).throw(AssertionError("cli called")))
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe", "--no-browser"])
    desktop.main()
    assert started == []
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe"])
    desktop.main()
    assert started == [desktop.page(f"http://127.0.0.1:{home.port}/")]


def test_second_start_brings_the_running_window_forward(home, started, monkeypatch):
    assert desktop.ask_running_copy() is False  # nothing running yet
    shown = threading.Event()
    first = desktop.Control()
    first.on_show(shown.set)
    desktop.main()
    assert shown.wait(2) and started == []
    shown.clear()
    monkeypatch.setattr(sys, "argv", ["DropCatch.exe", "--background"])  # Windows signs you in while it runs already
    desktop.main()
    assert started == [] and not shown.wait(0.2)


def test_two_clicks_in_a_row_open_one_app(home, started):
    """The second program starts while the first one isn't there to be asked yet, and long before its window is."""
    first = []
    threading.Timer(0.25, lambda: first.append(desktop.Control())).start()
    t = time.monotonic()
    desktop.main()
    assert started == [] and 0.2 < time.monotonic() - t < 2
    shown = threading.Event()
    first[0].on_show(shown.set)  # the window is there now, and it was asked for
    assert shown.wait(1)


def test_a_port_of_another_program_is_left_alone(home, started):
    """Something else took the port DropCatch had last time: it takes the next free one, without a long wait."""
    home.place.listen()

    def other():
        while True:
            try:
                c, _ = home.place.accept()
            except OSError:
                return
            with c:
                c.recv(1000)
                c.sendall(b"HTTP/1.1 404 Not Found\r\ncontent-length: 0\r\n\r\n")
    threading.Thread(target=other, daemon=True).start()
    (home.dir / "control.txt").write_text(str(home.port))  # left from last time, and it has nothing to say either
    t = time.monotonic()
    with pytest.raises(SystemExit):
        desktop.main()
    assert len(started) == 1 and started[0] != home.port and time.monotonic() - t < 3
    assert (home.dir / "port.txt").read_text() == str(started[0])


def test_nobody_is_asked_when_the_port_is_free(home, started, monkeypatch):
    """Asking an empty port takes Windows a second: that was the longest part of every start."""
    home.place.close()
    monkeypatch.setattr(desktop, "ours", lambda port: pytest.fail("asked"))
    monkeypatch.setattr(desktop, "ask_running_copy", lambda *a: pytest.fail("asked"))
    with pytest.raises(SystemExit):
        desktop.main()
    assert started == [home.port]


# ---------------------------------------------------------------- the app gets ready beside the window
@pytest.fixture
def quiet_app(monkeypatch):
    from dropcatch.web import app
    real = app.create_app
    monkeypatch.setattr(app, "create_app", lambda db: real(db, start_services=False))


def test_the_app_starts_beside_the_window(home, quiet_app, monkeypatch, tmp_path):
    monkeypatch.setenv("DROPCATCH_UPDATED", str(tmp_path / "up"))
    c = desktop.Console(str(home.dir / "dropcatch.db"), desktop.hold(0))
    c.on_quit(c.stop)
    assert c.ready() and desktop.ours(c.port) is True
    assert (tmp_path / "up").exists()  # the update helper learns that this version works
    assert c.updates.quit == c.stop
    c.updates.quit()
    c.thread.join(10)
    assert not c.thread.is_alive() and desktop.hold(c.port) is not None


def test_an_app_that_cannot_start_says_so(home, monkeypatch, caplog):
    from dropcatch.web import app
    monkeypatch.setattr(app, "create_app", lambda db: (_ for _ in ()).throw(OSError("disk full")))
    c = desktop.Console(str(home.dir / "dropcatch.db"), desktop.hold(0))
    assert c.ready() is False and "disk full" in caplog.text


class FakeWindow:
    """The part of a pywebview window that run_window uses, and what was done with it."""

    def __init__(self, title, **k):
        self.did, self.options, self.events = [], k, types.SimpleNamespace(**{e: [] for e in ("closing", "shown", "loaded")})
        for e in vars(self.events):
            setattr(self.events, e, type("Event", (list,), {"__iadd__": lambda s, f: (s.append(f), s)[1]})())
        self.closed = threading.Event()

    def expose(self, *f):
        self.exposed = f

    def destroy(self):
        self.did.append("destroy")
        self.closed.set()

    def __getattr__(self, what):
        return lambda *a: self.did.append((what, *a) if a else what)


@pytest.fixture
def fake_window(monkeypatch):
    """run_window without Windows. start(func) runs until the window is closed, as the real one does."""
    got = types.SimpleNamespace(window=None, tray=None, during=lambda: None)

    def create(title, **k):
        got.window = FakeWindow(title, **k)
        return got.window

    def start(func, **k):
        t = threading.Thread(target=func)
        t.start()
        got.during()
        t.join(20)
        got.window.closed.wait(5)
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=create, start=start, settings={}, renderer="fake"))
    monkeypatch.setattr(desktop, "make_tray", lambda *a: setattr(got, "tray", types.SimpleNamespace(run_detached=lambda: None, stop=lambda: None, notify=lambda *a: None)) or got.tray)
    monkeypatch.setenv("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
    return got


def test_the_window_opens_before_the_app_is_ready(home, quiet_app, fake_window, monkeypatch):
    import dropcatch.web.app as app
    make, go = app.create_app, threading.Event()
    monkeypatch.setattr(app, "create_app", lambda db: go.wait(10) and make(db))
    control, c = desktop.Control(), desktop.Console(str(home.dir / "dropcatch.db"), desktop.hold(0))

    def during():
        w = fake_window.window
        assert desktop.LOADING[:20] in w.options["html"] and not w.did  # it is there, and says it is starting
        assert desktop.ask_running_copy()  # a second click at this moment
        go.set()
        end = time.monotonic() + 15
        while fake_window.tray is None and time.monotonic() < end:
            time.sleep(0.01)
        assert w.did[0] == ("load_url", desktop.page(f"http://127.0.0.1:{c.port}/")) and "show" in w.did
        time.sleep(0.1)
        assert w.events.closing[0]() is False and w.did[-1] == "hide"  # closing it hides it in the tray
        c.updates.quit()  # an update closes it for good
        assert w.did[-1] == "destroy" and w.events.closing[0]() is True
    fake_window.during = during
    desktop.run_window(f"http://127.0.0.1:{c.port}/", False, c, control)
    c.thread.join(10)
    assert not c.thread.is_alive()


def test_closing_the_window_while_it_starts_is_no_error(home, fake_window, monkeypatch):
    import dropcatch.web.app as app
    go = threading.Event()
    monkeypatch.setattr(app, "create_app", lambda db: go.wait(10) and None)
    monkeypatch.setattr(desktop, "message_box", lambda text: pytest.fail(text))
    c = desktop.Console(str(home.dir / "dropcatch.db"), desktop.hold(0))

    def during():
        assert fake_window.window.events.closing[0]() is True
        fake_window.window.closed.set()
    fake_window.during = during
    desktop.run_window("http://127.0.0.1:1/", False, c, desktop.Control())
    assert fake_window.window.did == [] and fake_window.tray is None
    go.set()


def test_the_empty_window_has_the_colour_of_your_theme(home, fake_window, monkeypatch):
    assert desktop.last_color() == desktop.BASE
    (home.dir / "color.txt").write_text("url(x)")
    assert desktop.last_color() == desktop.BASE
    c = types.SimpleNamespace(on_quit=lambda f: None, ready=lambda: True, stop=lambda: None, stopping=False)

    def during():
        w = fake_window.window
        w.native = types.SimpleNamespace(Handle=types.SimpleNamespace(ToInt64=lambda: 7))
        w.exposed[0]("#fff4e6")
        w.closed.set()
    fake_window.during = during
    desktop.run_window("http://127.0.0.1:1/", False, c, desktop.Control())
    assert desktop.last_color() == "#fff4e6"
    desktop.run_window("http://127.0.0.1:1/", False, c, desktop.Control())
    w = fake_window.window
    assert w.options["background_color"] == "#fff4e6" and "background:#fff4e6" in w.options["html"]


@pytest.fixture
def own_log(home, tmp_path, monkeypatch):
    """main() of the built app, with another copy already running, so it only sets up its log and stops."""
    before, level, opened, open_log = logging.root.handlers[:], logging.root.level, [], desktop.open_log
    monkeypatch.setattr(desktop, "opened", opened, raising=False)
    monkeypatch.setattr(desktop, "open_log", lambda: opened.append(open_log()) or opened[-1])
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
