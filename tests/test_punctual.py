import os
import statistics

from dropcatch import punctual


async def test_planned_requests_leave_on_time():
    """Windows alone would be up to 15 ms late. The tests also run there, on every test build."""
    assert punctual.start() is (os.name == "nt")
    assert statistics.median(await punctual.lateness(40)) < 6


async def test_the_app_asks_for_it_where_its_requests_are_made(tmp_path, monkeypatch):
    import threading

    from dropcatch.web.app import create_app
    asked = []
    monkeypatch.setattr(punctual, "start", lambda: asked.append(threading.current_thread()))
    app = create_app(str(tmp_path / "x.db"), start_services=False)
    svc = app.state.svc
    monkeypatch.setattr("dropcatch.web.app.asyncio.create_task", lambda c: c.close())
    monkeypatch.setattr(svc.races, "recover", lambda: None)
    svc.start()
    assert asked == [threading.current_thread()]
