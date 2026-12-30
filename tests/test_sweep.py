"""Plain DNS questions, many at once, against a name server of our own on this computer."""
import socket
import struct
import threading

import pytest

from dropcatch import sweep

HAVE = {"example.com", "wikipedia.org", "alpha.net", "alpha.org", "beta.net", "dead.org", "empty.net", "home.net"}


class Server(threading.Thread):
    """Knows HAVE. deaf: how many packets it swallows first. lies: says yes to everything."""

    def __init__(self, deaf=0, lies=False, silent=()):
        super().__init__(daemon=True)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 0))
        self.deaf, self.lies, self.silent, self.asked = deaf, lies, silent, []
        self.about = {"at": [list(self.s.getsockname())], "most": 5000}
        self.start()

    def run(self):
        while True:
            try:
                d, who = self.s.recvfrom(600)
            except OSError:
                return
            i, parts = 12, []
            while d[i]:
                parts.append(d[i + 1:i + 1 + d[i]].decode())
                i += d[i] + 1
            name, q = ".".join(parts), d[12:i + 5]
            self.asked.append(name)
            if self.deaf > 0 or name in self.silent:
                self.deaf -= 1
                continue
            say = lambda code, ip=None: self.s.sendto(d[:2] + bytes((0x81, 0x80 | code)) + struct.pack(">4H", 1, 1 if ip else 0, 0, 0) + q  # noqa: E731
                                                      + (b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + bytes(ip) if ip else b""), who)
            self.s.sendto(b"\0\0" + d[2:], who)  # noise: not an answer, and somebody else's number
            if self.lies:
                say(0, (5, 5, 5, 5))
            elif name not in HAVE:
                say(3)
            elif name.startswith("dead"):
                say(2)
            else:
                say(0, None if name.startswith("empty") else (127, 0, 0, 1) if name.startswith("home") else (93, 184, 216, 34))


@pytest.fixture
def serve():
    made = []

    def one(**kw):
        made.append(Server(**kw))
        return made[-1]
    yield one
    for s in made:
        s.s.close()


def test_all_and_any(serve):
    s, exts = serve(), ("org", "net")
    jobs = [(w, exts) for w in ("alpha", "beta", "nobody", "dead", "empty", "home")]
    got, left = sweep.ask(jobs, True, [s.about])
    assert got == [(exts, False), ((), False), ((), False), ((), False), ((), False), ((), False)] and left[0]["rate"] > 0
    assert "beta.net" not in s.asked and s.asked.count("dead.org") == 2  # out after the first; a broken one is asked about twice
    got, _ = sweep.ask(jobs, False, [s.about])
    assert [set(h) for h, _ in got] == [{"org", "net"}, {"net"}, set(), set(), set(), set()]


def test_a_lost_question_is_asked_again(serve, monkeypatch):
    monkeypatch.setattr(sweep, "WAIT", 0.1)
    s = serve(deaf=3)
    got, _ = sweep.ask([("alpha", ("org", "net")), ("nobody", ("org",))], False, [s.about])
    assert set(got[0][0]) == {"org", "net"} and got[1] == ((), False) and len(s.asked) == 6
    quiet = serve(silent=("alpha.org",))
    assert sweep.ask([("alpha", ("org",))], True, [quiet.about])[0] == [((), True)] and quiet.asked.count("alpha.org") == sweep.TRIES


def test_the_slow_ones_come_back_unanswered(serve, monkeypatch):
    monkeypatch.setattr(sweep, "GRACE", 0.1)
    got, _ = sweep.ask([("alpha", ("org",)), ("nobody", ("org",))], True, [serve(silent=("alpha.org",)).about], False)
    assert got == [None, ((), False)]


def test_a_server_that_lies_or_is_silent_is_not_used(serve, monkeypatch):
    monkeypatch.setattr(sweep, "WAIT", 0.1)
    good, liar, mute = serve(), serve(lies=True), serve(deaf=10 ** 9)
    assert sweep.honest([liar.about, good.about, mute.about]) == [good.about]


def test_it_slows_down_when_answers_stay_away():
    v = sweep._Server({"at": [["127.0.0.1", 9]], "most": 1000, "rate": 1000})
    now = v.since
    v.sent, v.lost = 1000, 300
    v.pace(now + 1)
    assert v.rate == 600
    v.sent, v.lost = 600, 0
    v.pace(now + 2)
    assert v.rate == 900
    for s in v.socks:
        s.close()


@pytest.mark.parametrize("data", [b"\0" * 12, b"\0\0\x81\x80\0\1\0\5\0\0\0\0\3abc", b"\0\0\x81\x80\0\1\xff\xff\0\0\0\0\0\0\1\0\1" + b"\xc0\x0c" * 9])
def test_a_broken_answer_does_no_harm(data):
    assert not sweep.answer(data)
