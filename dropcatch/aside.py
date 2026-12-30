"""Background reading steps aside while the app is answering you.

Python runs one thread at a time. While one reads a list of 300,000 names, every small step of an answer waits for its
turn, and a page that takes 30 ms takes two seconds. So a loop over a long list asks here now and then whether an answer
is being made, and sleeps until it is out. With nothing to answer it runs at full speed.
"""
from __future__ import annotations

import json
import threading
import time
from contextvars import ContextVar

LONG = 2.0   # an answer that takes longer than this is itself waiting for something: the reading goes on
WAIT = 0.25  # the longest pause before the reading does a little again, however busy the app is
EVERY = 0.002

_busy: dict[int, float] = {}  # answers being made -> since when
_mine: ContextVar[int] = ContextVar("answer", default=0)  # work done for an answer doesn't wait for that same answer


class Answering:
    """ASGI middleware: notes which requests are being answered."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        key = id(scope)
        _busy[key] = time.monotonic()
        _mine.set(key)
        try:
            await self.app(scope, receive, send)
        finally:
            _busy.pop(key, None)


class Unchanged:
    """ASGI middleware: a window that has this very answer already (it sends the mark it came with) gets a 304 without a body."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        had = scope["type"] == "http" and scope["method"] == "GET" and dict(scope["headers"]).get(b"if-none-match")
        if not had:
            return await self.app(scope, receive, send)
        same = False

        async def answer(message):
            nonlocal same
            if message["type"] == "http.response.start" and message["status"] == 200 and dict(message["headers"]).get(b"etag") == had:
                same = True
                await send({**message, "status": 304, "headers": [(k, v) for k, v in message["headers"] if k not in (b"content-length", b"content-type")]})
                await send({"type": "http.response.body", "body": b""})
            elif not same:
                await send(message)
        await self.app(scope, receive, answer)


def answering() -> bool:
    now, mine = time.monotonic(), _mine.get()
    return any(now - t < LONG and k != mine for k, t in list(_busy.items()))


def step_aside() -> None:
    """Called from a background thread between two pieces of work."""
    if not _busy or threading.current_thread() is threading.main_thread():
        return
    end = time.monotonic() + WAIT
    while answering() and time.monotonic() < end:
        time.sleep(EVERY)


def politely(items, every: int = 50):
    """The same items, with a look now and then whether to step aside."""
    for i, x in enumerate(items):
        if not i % every:
            step_aside()
        yield x


def in_order(items, key=str) -> list:
    """The same as sorted(items, key=key), in parts. Python runs nothing else while it sorts, and 300,000 names take 0.2 s."""
    parts: dict[str, list] = {}
    for x in items:
        parts.setdefault(key(x)[:2], []).append(x)
    return [x for k in sorted(parts) for x in sorted(parts[k], key=key)]


class Raw:
    """Something whose JSON was made before: to_json() puts the text in as it is."""
    __slots__ = ("text",)

    def __init__(self, x):
        self.text = to_json(x)


def _text(x) -> str:
    return json.dumps(x, separators=(",", ":"), default=str)


def to_json(x, some: int = 50) -> str:
    """The same as json.dumps, in small pieces. Python runs nothing else while it writes one text, so a page of a thousand
    names made in one go would hold up the next request of a race."""
    out: list[str] = []

    def write(x) -> None:
        if isinstance(x, Raw):
            out.append(x.text)
        elif isinstance(x, dict) and any(isinstance(v, (dict, list, Raw)) for v in x.values()) and all(type(k) is str for k in x):
            start = "{"
            for k, v in x.items():
                out.append(f"{start}{_text(k)}:")
                write(v)
                start = ","
            out.append("}")
        elif isinstance(x, list) and len(x) > some:
            for i in range(0, len(x), some):
                out.append(("," if i else "[") + _text(x[i:i + some])[1:-1])
            out.append("]")
        else:
            out.append(_text(x))
    write(x)
    return "".join(out)
