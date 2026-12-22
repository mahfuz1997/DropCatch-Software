import socket
import struct
import threading
import time

import pytest

from dropcatch import clock


@pytest.fixture(autouse=True)
def _reset():
    yield
    clock._offset = 0.0


def serve(shift, spoof=False):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))

    def go():
        data, who = s.recvfrom(100)
        now = time.time() + shift + clock.NTP_EPOCH
        stamp = struct.pack("!II", int(now), int(now % 1 * 2**32))
        s.sendto(bytes([0x24, 1]) + bytes(22) + (bytes(8) if spoof else data[40:48]) + stamp + stamp, who)
        s.close()
    threading.Thread(target=go, daemon=True).start()
    return s.getsockname()[1]


def test_reads_a_time_server():
    off, trip = clock.ask_ntp("127.0.0.1", serve(7.25))
    assert abs(off - 7.25) < 0.05 and trip < 0.5


def test_an_answer_to_someone_else_is_refused():
    with pytest.raises(ValueError):
        clock.ask_ntp("127.0.0.1", serve(7, spoof=True))


def test_servers_must_agree():
    assert clock.agree([(3.0, 0.1)]) is None
    assert clock.agree([(3.0, 0.1), (900.0, 0.01)]) is None
    assert clock.agree([(3.0, 0.1), (3.1, 0.02), (900.0, 0.01)]) == 3.1


async def test_correction_reaches_every_timer(monkeypatch, db):
    monkeypatch.setattr(clock, "ask_ntp", lambda h: (40.0, 0.01))
    c = clock.Clock()
    st = await c.measure()
    assert st["ok"] and c.status()["wrong"]
    from dropcatch import engine
    from dropcatch.db import now_iso, parse_dt
    assert 39 < engine.utcnow().timestamp() - time.time() < 41
    assert 39 < parse_dt(now_iso()).timestamp() - time.time() < 41


async def test_no_answer_keeps_the_pc_clock(monkeypatch):
    def fail(*a):
        raise OSError

    async def fail2(*a):
        raise OSError
    monkeypatch.setattr(clock, "ask_ntp", fail)
    monkeypatch.setattr(clock, "ask_web", fail2)
    c = clock.Clock()
    assert (await c.measure())["ok"] is False and clock._offset == 0


async def test_web_time_only_corrects_a_clearly_wrong_clock(monkeypatch):
    def fail(*a):
        raise OSError
    monkeypatch.setattr(clock, "ask_ntp", fail)
    for off, want in ((0.8, 0.0), (65.0, 65.0)):
        async def web(c, u, off=off):
            return off, 0.1
        monkeypatch.setattr(clock, "ask_web", web)
        await clock.Clock().measure()
        assert clock._offset == want
