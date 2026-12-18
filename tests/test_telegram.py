"""Telegram alerts: sent next to email, token never shown, chat ID found from the bot's messages. No network."""
import httpx
import pytest
import respx
from test_web import H, client, login  # noqa: F401

from dropcatch.notify import TELEGRAM_API, TELEGRAM_MAX, Notifier, telegram_text

TOKEN = "123456789:AAH-abcdefghijklmnopqrstuvwxyz0123456"
SEND = f"{TELEGRAM_API}/bot{TOKEN}/sendMessage"
UPDATES = f"{TELEGRAM_API}/bot{TOKEN}/getUpdates"


def setup(db, **kw):
    db.set_setting("telegram", {"bot_token": TOKEN, "chat_id": "42", "enabled": True, **kw})


@pytest.mark.asyncio
@respx.mock
async def test_alert_goes_to_telegram_and_obeys_the_event_switches(db):
    setup(db)
    route = respx.post(SEND).mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
    n = Notifier(db)
    assert n.configured() and not n.email_ready()
    assert await n.send("caught", "Caught lawyer.com", "lawyer.com was registered.") is None
    sent = route.calls[0].request
    body = __import__("json").loads(sent.content)
    assert body["chat_id"] == "42" and body["text"].startswith("DropCatch: Caught lawyer.com")
    db.set_setting("notify", {**db.setting("notify"), "caught": False})
    await n.send("caught", "Caught again", "x")
    assert route.call_count == 1  # switched off: nothing sent
    setup(db, enabled=False)
    assert not n.telegram_ready()


@pytest.mark.asyncio
@respx.mock
async def test_telegram_errors_are_reported_without_the_token(db):
    setup(db)
    respx.post(SEND).mock(return_value=httpx.Response(403, json={"ok": False, "description": "Forbidden: bot was blocked by the user"}))
    err = await Notifier(db).send("caught", "x", "y")
    assert "bot was blocked" in err and TOKEN not in err
    respx.post(SEND).mock(side_effect=httpx.ConnectError(f"cannot reach {SEND}"))
    err = await Notifier(db).send("caught", "x", "y")
    assert err.startswith("telegram:") and TOKEN not in err


def test_long_messages_are_cut_to_telegrams_limit():
    t = telegram_text("Daily list", "a.com\n" * 2000)
    assert len(t) <= TELEGRAM_MAX and t.endswith("see the app)")


@respx.mock
def test_settings_page_find_chat_and_test_message(client):  # noqa: F811
    login(client)
    client.put("/api/settings", json={"telegram": {"bot_token": "my bot", "chat_id": "", "enabled": True}}, headers=H)
    r = client.post("/api/settings/telegram-chat", headers=H)
    assert r.status_code == 400 and "doesn't look like a bot token" in r.json()["detail"]
    r = client.put("/api/settings", json={"telegram": {"bot_token": TOKEN, "chat_id": "", "enabled": True}}, headers=H)
    assert r.status_code == 200
    s = client.get("/api/settings").json()["telegram"]
    assert s["bot_token"] == "••••••••"  # never sent back to the browser
    # saving the form again with the mask keeps the real token
    client.put("/api/settings", json={"telegram": s}, headers=H)
    respx.get(UPDATES).mock(return_value=httpx.Response(200, json={"ok": True, "result": []}))
    r = client.post("/api/settings/telegram-chat", headers=H)
    assert r.status_code == 400 and "press Start" in r.json()["detail"]
    respx.get(UPDATES).mock(return_value=httpx.Response(200, json={"ok": True, "result": [
        {"update_id": 1, "message": {"chat": {"id": 987654321, "first_name": "Mahi", "type": "private"}, "text": "/start"}}]}))
    r = client.post("/api/settings/telegram-chat", headers=H)
    assert r.json() == {"ok": True, "chat_id": "987654321", "name": "Mahi"}
    route = respx.post(SEND).mock(return_value=httpx.Response(200, json={"ok": True, "result": {}}))
    assert client.post("/api/settings/test-telegram", headers=H).status_code == 200
    assert __import__("json").loads(route.calls[0].request.content)["chat_id"] == "987654321"
    # the email test stays email-only
    r = client.post("/api/settings/test-email", headers=H)
    assert r.status_code == 400 and r.json()["detail"] == "SMTP is not configured" and route.call_count == 1
